"""Data from the test assignment."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from marketplace_analytics.integrations.clients import MockClient
from marketplace_analytics.integrations.sync import sync_sales
from marketplace_analytics.inventory.models import Listing, Marketplace, Product
from marketplace_analytics.inventory.service import NewReceipt, add_product, add_receipt

REPORT_START = date(2026, 12, 1)
REPORT_END = date(2026, 12, 31)


def load_demo_data(session: Session) -> bool:
    """Fill an empty database with the receipts, sales and expenses of the assignment.

    Receipts are entered as a person would do it; sales and expenses come through the import from marketplaces.

    Args:
        session: Session of the current transaction.

    Returns:
        False if the database already has products; then nothing is changed.
    """
    if session.scalar(select(Product.id).limit(1)) is not None:
        return False

    session.add_all([Marketplace(code="ozon", name="Ozon"), Marketplace(code="wb", name="Wildberries")])
    first = add_product(session, "Товар А").id
    second = add_product(session, "Товар Б").id
    session.add_all(
        [
            Listing(product_id=first, marketplace_code="ozon", external_sku="715001"),
            Listing(product_id=first, marketplace_code="wb", external_sku="22330001"),
            Listing(product_id=second, marketplace_code="ozon", external_sku="715002"),
            Listing(product_id=second, marketplace_code="wb", external_sku="22330002"),
        ]
    )
    for product_id, day, quantity, unit_cost in (
        (first, date(2026, 12, 1), 1, 800_00),
        (first, date(2026, 12, 3), 3, 1_000_00),
        (second, date(2026, 12, 4), 5, 600_00),
    ):
        add_receipt(session, NewReceipt(product_id=product_id, received_on=day, quantity=quantity, unit_cost=unit_cost))
    for code in ("ozon", "wb"):
        sync_sales(session, MockClient(code, "initial"), REPORT_START, REPORT_END)
    return True
