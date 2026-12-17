"""Reports for management. The module only reads; all sums are calculated by SQL from the files next to it."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from sqlalchemy import Date, Integer, String, bindparam, text
from sqlalchemy.orm import Session
from sqlalchemy.sql.selectable import TextualSelect

_SQL_DIR = Path(__file__).parent / "sql"
_PARAMETER_TYPES: dict[str, type[Date | Integer | String]] = {
    "date_from": Date,
    "date_to": Date,
    "as_of": Date,
    "product_id": Integer,
    "sale_id": Integer,
    "marketplace_code": String,
}


@dataclass(frozen=True, slots=True, kw_only=True)
class ReportFilter:
    """What goes into a report. An empty value means "no restriction"."""

    date_from: date | None = None
    date_to: date | None = None
    product_id: int | None = None
    marketplace_code: str | None = None
    sale_id: int | None = None

    def parameters(self) -> dict[str, Any]:
        """Return the parameters for SQL; open dates become the widest range, so the query stays simple."""
        return {
            "date_from": self.date_from or date.min,
            "date_to": self.date_to or date.max,
            "product_id": self.product_id,
            "marketplace_code": self.marketplace_code,
            "sale_id": self.sale_id,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class Figures:
    """Financial figures of a sale or of a group of sales, in kopecks."""

    quantity: int = 0
    revenue: int = 0
    cost: int = 0
    commission: int = 0
    logistics: int = 0
    advertising: int = 0
    profit: int = 0

    @property
    def expenses(self) -> int:
        """Return all expenses of the marketplace, without the cost of goods."""
        return self.commission + self.logistics + self.advertising

    @property
    def margin(self) -> float | None:
        """Return the share of profit in revenue, or None when there is no revenue."""
        return self.profit / self.revenue if self.revenue else None

    @property
    def expense_share(self) -> float | None:
        """Return the share of expenses in revenue, or None when there is no revenue."""
        return self.expenses / self.revenue if self.revenue else None


@dataclass(frozen=True, slots=True, kw_only=True)
class BreakdownRow(Figures):
    """Figures of one product on one marketplace."""

    product_id: int
    product_name: str
    marketplace_code: str
    marketplace_name: str
    sales_count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class GroupRow(Figures):
    """Figures of a product or of a marketplace."""

    key: int | str
    name: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SaleRow(Figures):
    """Figures of one sale."""

    sale_id: int
    sold_on: date
    product_id: int
    product_name: str
    marketplace_code: str
    marketplace_name: str
    external_id: str | None
    unit_price: int


@dataclass(frozen=True, slots=True, kw_only=True)
class CostPart:
    """A part of a sale taken by FIFO from one receipt."""

    sale_id: int
    receipt_id: int
    received_on: date
    quantity: int
    unit_cost: int
    cost: int


@dataclass(frozen=True, slots=True, kw_only=True)
class BatchRow:
    """A receipt and what is left of it."""

    receipt_id: int
    received_on: date
    product_id: int
    product_name: str
    quantity: int
    unit_cost: int
    remaining: int
    remaining_value: int


@dataclass(frozen=True, slots=True, kw_only=True)
class StockRow:
    """Stock of one product over all its batches."""

    product_id: int
    product_name: str
    quantity: int
    value: int


@dataclass(frozen=True, slots=True, kw_only=True)
class ProfitReport:
    """Figures of the company with both breakdowns. All of them come from the same rows."""

    total: Figures
    by_product: list[GroupRow]
    by_marketplace: list[GroupRow]
    rows: list[BreakdownRow]


@cache
def _query(name: str, date_column: str | None = None) -> tuple[TextualSelect, frozenset[str]]:
    """Read a query from its file and describe the types of its parameters and dates."""
    statement = text((_SQL_DIR / f"{name}.sql").read_text(encoding="utf-8"))
    used = frozenset(parameter for parameter in _PARAMETER_TYPES if f":{parameter}" in statement.text)
    typed = statement.bindparams(*(bindparam(parameter, type_=_PARAMETER_TYPES[parameter]) for parameter in used))
    return typed.columns(**({date_column: Date} if date_column else {})), used


def _run[T](
    session: Session, factory: Callable[..., T], query: tuple[TextualSelect, frozenset[str]], values: dict[str, Any]
) -> list[T]:
    statement, used = query
    result = session.execute(statement, {name: value for name, value in values.items() if name in used})
    return [factory(**row) for row in result.mappings()]


def _add(rows: Iterable[Figures]) -> Figures:
    total = Figures()
    for row in rows:
        total = replace(
            total,
            quantity=total.quantity + row.quantity,
            revenue=total.revenue + row.revenue,
            cost=total.cost + row.cost,
            commission=total.commission + row.commission,
            logistics=total.logistics + row.logistics,
            advertising=total.advertising + row.advertising,
            profit=total.profit + row.profit,
        )
    return total


def _group(rows: list[BreakdownRow], label: Callable[[BreakdownRow], tuple[int | str, str]]) -> list[GroupRow]:
    groups: dict[tuple[int | str, str], list[BreakdownRow]] = {}
    for row in rows:
        groups.setdefault(label(row), []).append(row)
    result = []
    for (key, name), members in groups.items():
        total = _add(members)
        result.append(
            GroupRow(
                key=key,
                name=name,
                quantity=total.quantity,
                revenue=total.revenue,
                cost=total.cost,
                commission=total.commission,
                logistics=total.logistics,
                advertising=total.advertising,
                profit=total.profit,
            )
        )
    return sorted(result, key=lambda group: (-group.profit, group.name))


def get_profit_report(session: Session, filters: ReportFilter) -> ProfitReport:
    """Build the profit report: the company as a whole, products and marketplaces."""
    rows = _run(session, BreakdownRow, _query("profit_breakdown"), filters.parameters())
    return ProfitReport(
        total=_add(rows),
        by_product=_group(rows, lambda row: (row.product_id, row.product_name)),
        by_marketplace=_group(rows, lambda row: (row.marketplace_code, row.marketplace_name)),
        rows=rows,
    )


def get_sales(session: Session, filters: ReportFilter) -> list[SaleRow]:
    """Return sales with their profit, the newest first."""
    return _run(session, SaleRow, _query("sales", "sold_on"), filters.parameters())


def get_cost_parts(session: Session, filters: ReportFilter) -> dict[int, list[CostPart]]:
    """Return, for every sale, the receipts its cost was taken from."""
    parts: dict[int, list[CostPart]] = {}
    for part in _run(session, CostPart, _query("cost_parts", "received_on"), filters.parameters()):
        parts.setdefault(part.sale_id, []).append(part)
    return parts


def get_batches(session: Session, as_of: date | None = None, product_id: int | None = None) -> list[BatchRow]:
    """Return receipts with their remains at the end of the day `as_of` (now, if it is not given)."""
    values = {"as_of": as_of or date.max, "product_id": product_id}
    return _run(session, BatchRow, _query("stock", "received_on"), values)


def summarize_stock(batches: Iterable[BatchRow]) -> list[StockRow]:
    """Add batches up to the stock of products, the most expensive first. Sold-out products are kept with zeros."""
    groups: dict[tuple[int, str], list[BatchRow]] = {}
    for batch in batches:
        groups.setdefault((batch.product_id, batch.product_name), []).append(batch)
    rows = [
        StockRow(
            product_id=product_id,
            product_name=name,
            quantity=sum(batch.remaining for batch in members),
            value=sum(batch.remaining_value for batch in members),
        )
        for (product_id, name), members in groups.items()
    ]
    return sorted(rows, key=lambda row: (-row.value, row.product_name))
