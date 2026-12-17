"""Operations that change goods accounting. Every change recalculates FIFO in the same transaction."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from marketplace_analytics.core.exceptions import DomainError
from marketplace_analytics.inventory import fifo
from marketplace_analytics.inventory.models import Expense, ExpenseKind, FifoAllocation, Product, Receipt, Sale


@dataclass(frozen=True, slots=True, kw_only=True)
class NewReceipt:
    """Data of a receipt. Money is in kopecks."""

    product_id: int
    received_on: date
    quantity: int
    unit_cost: int


@dataclass(frozen=True, slots=True, kw_only=True)
class SaleData:
    """Data of a sale, entered by hand or received from a marketplace. Money is in kopecks."""

    product_id: int
    marketplace_code: str
    sold_on: date
    quantity: int
    unit_price: int
    expenses: Mapping[ExpenseKind, int] = field(default_factory=dict)
    external_id: str | None = None


def rebuild_costs(session: Session, product_id: int) -> None:
    """Calculate FIFO of one product again over its whole history.

    The product row is locked first, so on PostgreSQL two operations with one product go one after another
    (on SQLite the whole writing transaction is exclusive anyway).

    Args:
        session: Session of the current transaction.
        product_id: The product whose receipts or sales have changed.

    Raises:
        NotEnoughStockError: With the change, some sale is no longer covered by stock.
    """
    session.flush()
    session.execute(select(Product.id).where(Product.id == product_id).with_for_update())
    receipts = session.execute(
        select(Receipt.id, Receipt.received_on, Receipt.quantity).where(Receipt.product_id == product_id)
    )
    sales = session.execute(select(Sale.id, Sale.sold_on, Sale.quantity).where(Sale.product_id == product_id)).all()
    allocations = fifo.allocate(
        [fifo.Movement(id_, day, quantity) for id_, day, quantity in receipts],
        [fifo.Movement(id_, day, quantity) for id_, day, quantity in sales],
    )
    own_sales = select(Sale.id).where(Sale.product_id == product_id)
    session.execute(
        delete(FifoAllocation).where(FifoAllocation.sale_id.in_(own_sales)),
        execution_options={"synchronize_session": False},
    )
    if allocations:
        session.execute(
            FifoAllocation.__table__.insert(),  # type: ignore[attr-defined]
            [{"sale_id": a.sale_id, "receipt_id": a.receipt_id, "quantity": a.quantity} for a in allocations],
        )


def add_product(session: Session, name: str) -> Product:
    """Add a product to the catalogue.

    Raises:
        DomainError: A product with this name already exists.
    """
    # Compared in Python: SQLite ignores case only for Latin letters.
    if name.casefold() in {existing.casefold() for existing in session.scalars(select(Product.name))}:
        raise DomainError(f"Товар «{name}» уже есть. Выберите его в списке.")
    product = Product(name=name)
    session.add(product)
    session.flush()
    return product


def add_receipt(session: Session, data: NewReceipt) -> Receipt:
    """Record a receipt and recalculate the cost of the sales it affects."""
    receipt = Receipt(
        product_id=data.product_id,
        received_on=data.received_on,
        quantity=data.quantity,
        unit_cost=data.unit_cost,
    )
    session.add(receipt)
    rebuild_costs(session, data.product_id)
    return receipt


def save_sale(session: Session, data: SaleData) -> Sale:
    """Record a sale, or update the one that already came from the marketplace under the same identifier.

    Args:
        session: Session of the current transaction.
        data: The sale as it must be after the call.

    Returns:
        The stored sale.

    Raises:
        NotEnoughStockError: There were not enough items in stock on the date of this or a later sale.
    """
    sale = None
    if data.external_id is not None:
        sale = session.scalar(
            select(Sale).where(Sale.marketplace_code == data.marketplace_code, Sale.external_id == data.external_id)
        )
    previous_product_id = sale.product_id if sale else data.product_id
    if sale is None:
        sale = Sale(marketplace_code=data.marketplace_code, external_id=data.external_id)
        session.add(sale)
    sale.product_id = data.product_id
    sale.sold_on = data.sold_on
    sale.quantity = data.quantity
    sale.unit_price = data.unit_price
    _set_expenses(sale, data.expenses)

    if previous_product_id != data.product_id:
        # Allocations to the batches of the former product are no longer valid.
        session.execute(delete(FifoAllocation).where(FifoAllocation.sale_id == sale.id))
        rebuild_costs(session, previous_product_id)
    rebuild_costs(session, data.product_id)
    return sale


def _set_expenses(sale: Sale, amounts: Mapping[ExpenseKind, int]) -> None:
    current = {expense.kind: expense for expense in sale.expenses}
    for kind in ExpenseKind:
        amount = amounts.get(kind, 0)
        if kind in current:
            current[kind].amount = amount
        elif amount:
            sale.expenses.append(Expense(kind=kind, amount=amount))
