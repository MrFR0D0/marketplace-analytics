"""FIFO as a pure function: no database, no framework, only dates and quantities."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from marketplace_analytics.core.exceptions import DomainError


@dataclass(frozen=True, slots=True)
class Movement:
    """A receipt or a sale of one product."""

    id: int
    day: date
    quantity: int


@dataclass(frozen=True, slots=True)
class Allocation:
    """A part of a sale covered by one receipt."""

    sale_id: int
    receipt_id: int
    quantity: int


class NotEnoughStockError(DomainError):
    """A sale needs more items than were in stock on its date."""

    def __init__(self, sale: Movement, available: int) -> None:
        """Describe the problem.

        Args:
            sale: The sale that cannot be covered.
            available: How many items were in stock for it.
        """
        self.sale = sale
        self.available = available
        super().__init__(
            f"Не хватает товара: для продажи {sale.day:%d.%m.%Y} нужно {sale.quantity} шт., "
            f"на эту дату доступно {available} шт."
        )


def _in_order(movement: Movement) -> tuple[date, int]:
    return movement.day, movement.id


def allocate(receipts: Iterable[Movement], sales: Iterable[Movement]) -> list[Allocation]:
    """Distribute sales over receipts: the items received first are sold first.

    Operations are ordered by date, and by identifier within a day. Items received on some day can be sold on the
    same day, but a sale never takes items that arrived later.

    Args:
        receipts: All receipts of one product.
        sales: All sales of the same product.

    Returns:
        Allocations in the order of sales; their quantities add up to the quantity of every sale.

    Raises:
        NotEnoughStockError: A sale exceeds the stock on its date.
    """
    batches = sorted(receipts, key=_in_order)
    allocations: list[Allocation] = []
    position = 0  # the batch being sold now
    taken = 0  # how many items of it are already sold

    for sale in sorted(sales, key=_in_order):
        needed = sale.quantity
        while needed:
            if position == len(batches) or batches[position].day > sale.day:
                raise NotEnoughStockError(sale, available=sale.quantity - needed)
            batch = batches[position]
            part = min(needed, batch.quantity - taken)
            allocations.append(Allocation(sale.id, batch.id, part))
            needed -= part
            taken += part
            if taken == batch.quantity:
                position += 1
                taken = 0
    return allocations
