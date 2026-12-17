"""Figures of the reports, compared with the ones calculated by hand from the assignment."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from sqlalchemy import select

from marketplace_analytics.core.database import Database
from marketplace_analytics.inventory.fifo import NotEnoughStockError
from marketplace_analytics.inventory.models import ExpenseKind, Product, Sale
from marketplace_analytics.inventory.service import NewReceipt, SaleData, add_receipt, save_sale
from marketplace_analytics.reporting.service import (
    ReportFilter,
    get_batches,
    get_cost_parts,
    get_profit_report,
    get_sales,
    summarize_stock,
)


def day(number: int) -> date:
    """Return a day of December 2026."""
    return date(2026, 12, number)


def get_product_id(database: Database, name: str = "Товар А") -> int:
    """Find a product of the assignment."""
    with database.read() as session:
        return session.scalars(select(Product.id).where(Product.name == name)).one()


def test_totals_of_the_assignment(database: Database) -> None:
    """Revenue, cost, expenses, profit, margin and stock of the original data."""
    with database.read() as session:
        total = get_profit_report(session, ReportFilter()).total
        stock = summarize_stock(get_batches(session))

    assert total.revenue == 6_900_00
    assert total.cost == 4_000_00
    assert total.expenses == 1_290_00
    assert total.profit == 1_610_00
    assert total.margin == pytest.approx(0.2333, abs=0.0001)
    assert [(row.product_name, row.quantity, row.value) for row in stock] == [
        ("Товар Б", 3, 1_800_00),
        ("Товар А", 1, 1_000_00),
    ]


def test_breakdowns_by_product_and_by_marketplace(database: Database) -> None:
    """Both breakdowns add up to the same profit."""
    with database.read() as session:
        report = get_profit_report(session, ReportFilter())

    assert {row.name: row.profit for row in report.by_product} == {"Товар А": 850_00, "Товар Б": 760_00}
    assert {row.name: row.profit for row in report.by_marketplace} == {"Ozon": 1_410_00, "Wildberries": 200_00}


def test_period_limits_sales_and_shows_the_stock_of_that_time(database: Database) -> None:
    """On December 5 one sale had been made; the later ones change neither the profit nor the stock."""
    with database.read() as session:
        total = get_profit_report(session, ReportFilter(date_from=day(5), date_to=day(5))).total
        stock = summarize_stock(get_batches(session, as_of=day(5)))

    assert total.profit == 650_00
    assert {row.product_name: row.quantity for row in stock} == {"Товар А": 2, "Товар Б": 5}


def test_backdated_receipt_changes_the_cost_of_past_sales(database: Database) -> None:
    """A cheap batch found to have arrived on November 30 is sold first, so the profit grows."""
    with database.write() as session:
        add_receipt(
            session,
            NewReceipt(
                product_id=get_product_id(database), received_on=date(2026, 11, 30), quantity=2, unit_cost=500_00
            ),
        )

    with database.read() as session:
        sales = {sale.sold_on: sale for sale in get_sales(session, ReportFilter())}
    assert sales[day(5)].cost == 2 * 500_00
    assert sales[day(6)].cost == 800_00


def test_sale_without_stock_is_refused_and_changes_nothing(database: Database) -> None:
    """One item is left, two are sold."""
    sale = SaleData(
        product_id=get_product_id(database),
        marketplace_code="wb",
        sold_on=day(10),
        quantity=2,
        unit_price=1_500_00,
        expenses={ExpenseKind.COMMISSION: 1_00},
    )
    with pytest.raises(NotEnoughStockError, match="нужно 2 шт., на эту дату доступно 1"), database.write() as session:
        save_sale(session, sale)

    with database.read() as session:
        assert len(session.scalars(select(Sale)).all()) == 3
        assert get_profit_report(session, ReportFilter()).total.profit == 1_610_00


def test_backdated_sale_is_refused_when_it_takes_items_of_a_later_sale(database: Database) -> None:
    """Two items were in stock on December 4 and both could be sold, but then the known sales lack goods."""
    sale = SaleData(
        product_id=get_product_id(database), marketplace_code="ozon", sold_on=day(4), quantity=2, unit_price=1_500_00
    )
    with pytest.raises(NotEnoughStockError, match=r"06\.12\.2026"), database.write() as session:
        save_sale(session, sale)


def test_money_invested_in_goods_is_either_sold_or_in_stock(database: Database) -> None:
    """Purchases = cost of sales + stock, and the cost of every sale is fully covered by batches."""
    with database.read() as session:
        batches = get_batches(session)
        sales = get_sales(session, ReportFilter())
        parts = get_cost_parts(session, ReportFilter())

    purchased = sum(batch.quantity * batch.unit_cost for batch in batches)
    assert purchased == sum(sale.cost for sale in sales) + sum(batch.remaining_value for batch in batches)
    for sale in sales:
        assert sum(part.quantity for part in parts[sale.sale_id]) == sale.quantity
        assert sum(part.cost for part in parts[sale.sale_id]) == sale.cost


def test_last_item_cannot_be_sold_twice_at_the_same_time(database: Database) -> None:
    """Eight simultaneous sales compete for one item: exactly one succeeds."""
    product_id = get_product_id(database)

    def sell(_: int) -> bool:
        data = SaleData(product_id=product_id, marketplace_code="wb", sold_on=day(10), quantity=1, unit_price=1_500_00)
        try:
            with database.write() as session:
                save_sale(session, data)
        except NotEnoughStockError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(sell, range(8))) == 1
