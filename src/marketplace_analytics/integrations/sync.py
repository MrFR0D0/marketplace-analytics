"""Import of sales: repeated data changes nothing, corrected data replaces the old, doubtful data waits for a person."""

import hashlib
import json
import logging
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from marketplace_analytics.core.exceptions import DomainError
from marketplace_analytics.integrations.clients import MarketplaceClient, MarketplaceOperation, Report
from marketplace_analytics.integrations.models import OperationStatus, RawOperation, RunStatus, SyncRun
from marketplace_analytics.inventory.models import Listing, Sale
from marketplace_analytics.inventory.service import SaleData, save_sale

logger = logging.getLogger(__name__)


def sync_sales(session: Session, client: MarketplaceClient, date_from: date, date_to: date) -> SyncRun:
    """Import sales of a period from one marketplace.

    The period is always requested again as a whole, because marketplaces correct reports afterwards. An operation
    that cannot be applied is kept in the journal with the reason and is tried again by every next import.

    Args:
        session: Session of the current transaction.
        client: Client of the marketplace.
        date_from: First day of the period.
        date_to: Last day of the period.

    Returns:
        The record of the import. Its status is `failed` when the report is unavailable or incomplete; then nothing
        is applied, because half of a report would look like a real drop in sales.
    """
    run = SyncRun(
        marketplace_code=client.marketplace_code,
        started_at=_now(),
        date_from=date_from,
        date_to=date_to,
        status=RunStatus.OK,
        received=0,
        created=0,
        updated=0,
        unchanged=0,
        rejected=0,
        message="",
    )
    session.add(run)
    session.flush()

    try:
        report = client.fetch(date_from, date_to)
    except Exception:
        logger.exception("Marketplace %s did not return a report", client.marketplace_code)
        run.status = RunStatus.FAILED
        run.message = "Площадка не вернула отчёт. Данные не изменены, повторите загрузку позже."
        return run

    run.received = len(report.operations)
    problem = _find_incompleteness(report)
    if problem:
        run.status = RunStatus.FAILED
        run.message = problem
        return run

    for operation in report.operations:
        _import_operation(session, run, operation)

    notes = []
    if run.rejected:
        notes.append(f"Операций, которые ждут решения: {run.rejected}.")
    missing = _find_missing(session, client.marketplace_code, report, date_from, date_to)
    if missing:
        notes.append(f"Есть в системе, но исчезли из отчёта площадки: {', '.join(missing)}.")
    if notes:
        run.status = RunStatus.ATTENTION
        run.message = " ".join(notes)
    return run


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _find_incompleteness(report: Report) -> str | None:
    """Compare the rows with the totals that the marketplace has sent separately."""
    if len(report.operations) != report.expected_count:
        return (
            f"Отчёт неполный: получено операций {len(report.operations)}, "
            f"площадка заявила {report.expected_count}. Данные не изменены."
        )
    revenue = sum(operation.quantity * operation.unit_price for operation in report.operations)
    if revenue != report.expected_revenue:
        return "Сумма продаж в строках не сходится с итогом площадки. Данные не изменены."
    return None


def _find_missing(session: Session, marketplace_code: str, report: Report, start: date, end: date) -> list[str]:
    """Find sales that the marketplace reported earlier but does not report any more."""
    known = session.scalars(
        select(Sale.external_id).where(
            Sale.marketplace_code == marketplace_code,
            Sale.external_id.is_not(None),
            Sale.sold_on.between(start, end),
        )
    )
    received = {operation.external_id for operation in report.operations}
    return sorted(external_id for external_id in known if external_id and external_id not in received)


def _hash(payload: Mapping[str, Any]) -> tuple[str, str]:
    """Serialize a payload so that the order of its keys does not matter, and return it with its hash."""
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return serialized, hashlib.sha256(serialized.encode()).hexdigest()


def _import_operation(session: Session, run: SyncRun, operation: MarketplaceOperation) -> None:
    payload, payload_hash = _hash(operation.payload)
    raw = session.scalar(
        select(RawOperation)
        .where(
            RawOperation.marketplace_code == run.marketplace_code,
            RawOperation.external_id == operation.external_id,
        )
        .order_by(RawOperation.version.desc())
        .limit(1)
    )
    if raw and raw.payload_hash == payload_hash and raw.status == OperationStatus.APPLIED:
        run.unchanged += 1
        return
    if raw is None or raw.payload_hash != payload_hash:
        raw = RawOperation(
            sync_run_id=run.id,
            marketplace_code=run.marketplace_code,
            external_id=operation.external_id,
            version=raw.version + 1 if raw else 1,
            payload_hash=payload_hash,
            payload=payload,
            status=OperationStatus.REJECTED,  # until it is applied below
            received_at=_now(),
        )
        session.add(raw)

    is_known = session.scalar(
        select(Sale.id).where(Sale.marketplace_code == run.marketplace_code, Sale.external_id == operation.external_id)
    )
    try:
        # A savepoint: a failure undoes this operation only, not the whole import.
        with session.begin_nested():
            _apply(session, run.marketplace_code, operation)
    except DomainError as error:
        raw.status = OperationStatus.REJECTED
        raw.error = str(error)
        run.rejected += 1
        return
    raw.status = OperationStatus.APPLIED
    raw.error = None
    if is_known:
        run.updated += 1
    else:
        run.created += 1


def _apply(session: Session, marketplace_code: str, operation: MarketplaceOperation) -> None:
    product_id = session.scalar(
        select(Listing.product_id).where(
            Listing.marketplace_code == marketplace_code, Listing.external_sku == operation.external_sku
        )
    )
    if product_id is None:
        raise DomainError(f"Артикул площадки {operation.external_sku} не привязан ни к одному товару.")
    save_sale(
        session,
        SaleData(
            product_id=product_id,
            marketplace_code=marketplace_code,
            sold_on=operation.sold_on,
            quantity=operation.quantity,
            unit_price=operation.unit_price,
            expenses=operation.expenses,
            external_id=operation.external_id,
        ),
    )
