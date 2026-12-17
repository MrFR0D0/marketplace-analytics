"""FIFO as a pure function."""

from datetime import date

import pytest

from marketplace_analytics.inventory.fifo import Allocation, Movement, NotEnoughStockError, allocate


def day(number: int) -> date:
    """Return a day of December 2026."""
    return date(2026, 12, number)


def test_sale_takes_the_oldest_batch_first_and_continues_with_the_next() -> None:
    """The first sale of the assignment: one item from the first batch and one from the second."""
    receipts = [Movement(1, day(1), 1), Movement(2, day(3), 3)]
    sales = [Movement(10, day(5), 2), Movement(11, day(6), 1)]

    assert allocate(receipts, sales) == [Allocation(10, 1, 1), Allocation(10, 2, 1), Allocation(11, 2, 1)]


def test_order_is_defined_by_dates_and_not_by_the_order_of_input() -> None:
    """A receipt entered later but dated earlier is sold first."""
    receipts = [Movement(1, day(3), 1), Movement(2, day(1), 1)]

    assert allocate(receipts, [Movement(10, day(5), 1)]) == [Allocation(10, 2, 1)]


def test_items_received_on_the_day_of_the_sale_can_be_sold() -> None:
    """Within a day, receipts come before sales."""
    assert allocate([Movement(1, day(5), 1)], [Movement(10, day(5), 1)]) == [Allocation(10, 1, 1)]


def test_sale_cannot_take_items_that_arrive_later() -> None:
    """The error says how many items were available on the date of the sale."""
    receipts = [Movement(1, day(1), 1), Movement(2, day(6), 10)]

    with pytest.raises(NotEnoughStockError) as error:
        allocate(receipts, [Movement(10, day(5), 3)])

    assert error.value.available == 1
