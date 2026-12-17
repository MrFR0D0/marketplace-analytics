"""Import from marketplaces."""

from datetime import date

from sqlalchemy import func, select

from marketplace_analytics.core.database import Database
from marketplace_analytics.demo import REPORT_END, REPORT_START
from marketplace_analytics.integrations.clients import MarketplaceClient, MockClient, Report
from marketplace_analytics.integrations.models import OperationStatus, RawOperation, RunStatus, SyncRun
from marketplace_analytics.integrations.sync import sync_sales
from marketplace_analytics.inventory.models import Listing, Sale
from marketplace_analytics.reporting.service import ReportFilter, get_profit_report


class FakeClient:
    """A client that returns a prepared report or fails."""

    marketplace_code = "ozon"

    def __init__(self, report: Report | None) -> None:
        """Remember the report; without it the client fails."""
        self._report = report

    def fetch(self, date_from: date, date_to: date) -> Report:
        """Return the report."""
        if self._report is None:
            raise ConnectionError
        return self._report


def run_import(database: Database, client: MarketplaceClient) -> SyncRun:
    """Import the period of the assignment."""
    with database.write() as session:
        return sync_sales(session, client, REPORT_START, REPORT_END)


def get_profit(database: Database) -> int:
    """Return the profit for all time."""
    with database.read() as session:
        return get_profit_report(session, ReportFilter()).total.profit


def test_repeated_import_changes_nothing(database: Database) -> None:
    """The same operations received again are recognised by their identifiers and content."""
    run = run_import(database, MockClient("ozon", "initial"))

    assert (run.status, run.created, run.updated, run.unchanged) == (RunStatus.OK, 0, 0, 2)
    assert get_profit(database) == 1_610_00


def test_corrected_operation_replaces_the_old_one_and_keeps_history(database: Database) -> None:
    """Ozon raised the commission of a past sale by 30 rubles."""
    run = run_import(database, MockClient("ozon", "corrected"))

    assert (run.created, run.updated, run.unchanged) == (0, 1, 1)
    assert get_profit(database) == 1_580_00
    with database.read() as session:
        versions = session.scalar(select(func.max(RawOperation.version)))
    assert versions == 2


def test_unknown_product_waits_for_a_decision_and_is_applied_later(database: Database) -> None:
    """One bad operation does not stop the others, and it is accepted as soon as the product is linked."""
    client = MockClient("wb", "corrected")
    run = run_import(database, client)
    assert (run.status, run.created, run.rejected) == (RunStatus.ATTENTION, 1, 1)
    assert get_profit(database) == 1_610_00 + 465_00

    with database.write() as session:
        product_id = session.scalars(select(Listing.product_id).where(Listing.external_sku == "22330002")).one()
        session.add(Listing(product_id=product_id, marketplace_code="wb", external_sku="22330999"))
    run = run_import(database, client)

    assert (run.status, run.created, run.rejected, run.unchanged) == (RunStatus.OK, 1, 0, 2)
    with database.read() as session:
        statuses = set(session.scalars(select(RawOperation.status)))
    assert statuses == {OperationStatus.APPLIED}


def test_incomplete_report_is_not_applied(database: Database) -> None:
    """The marketplace declared two operations and sent one."""
    full = MockClient("ozon", "corrected").fetch(REPORT_START, REPORT_END)
    half = Report(operations=full.operations[:1], expected_count=2, expected_revenue=full.expected_revenue)

    run = run_import(database, FakeClient(half))

    assert run.status == RunStatus.FAILED
    assert get_profit(database) == 1_610_00


def test_unavailable_marketplace_is_recorded(database: Database) -> None:
    """A failure of the network leaves a record in the journal and does not touch the data."""
    assert run_import(database, FakeClient(None)).status == RunStatus.FAILED
    assert get_profit(database) == 1_610_00


def test_operation_that_disappeared_is_reported_and_not_deleted(database: Database) -> None:
    """A sale missing from the new report is a question for a person."""
    run = run_import(database, FakeClient(Report(operations=[], expected_count=0, expected_revenue=0)))

    assert run.status == RunStatus.ATTENTION
    assert "48211-0105-1" in run.message
    with database.read() as session:
        assert session.scalar(select(func.count(Sale.id))) == 3
