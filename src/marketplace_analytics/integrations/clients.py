"""Clients of marketplaces.

A client hides the format of its marketplace: whatever comes from the API, the rest of the system sees a `Report`.
The clients here read saved answers instead of calling the network. The answers are simplified, but they keep what
makes the integration hard: every marketplace has its own field names, signs, identifiers and control totals.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from marketplace_analytics.inventory.models import ExpenseKind

_FIXTURES = Path(__file__).parent / "fixtures"


@dataclass(frozen=True, slots=True, kw_only=True)
class MarketplaceOperation:
    """A sale in the common format. Money is in kopecks."""

    external_id: str
    external_sku: str
    sold_on: date
    quantity: int
    unit_price: int
    expenses: Mapping[ExpenseKind, int]
    payload: Mapping[str, Any]


@dataclass(frozen=True, slots=True, kw_only=True)
class Report:
    """An answer of a marketplace for a period, with the totals the marketplace itself has calculated."""

    operations: list[MarketplaceOperation]
    expected_count: int
    expected_revenue: int


class MarketplaceClient(Protocol):
    """What the import needs from a marketplace."""

    marketplace_code: str

    def fetch(self, date_from: date, date_to: date) -> Report:
        """Return all sales of the period."""
        ...


def _kopecks(amount: str) -> int:
    """Convert an amount such as "-300.00" into kopecks without the sign (the API marks expenses with a minus)."""
    return abs(int(Decimal(amount) * 100))


def _parse_ozon(answer: dict[str, Any]) -> Report:
    operations = [
        MarketplaceOperation(
            external_id=item["posting_number"],
            external_sku=str(item["sku"]),
            sold_on=date.fromisoformat(item["accrual_date"]),
            quantity=item["quantity"],
            unit_price=_kopecks(item["seller_price"]),
            expenses={
                ExpenseKind.COMMISSION: _kopecks(item["accruals"]["sale_commission"]),
                ExpenseKind.LOGISTICS: _kopecks(item["accruals"]["delivery"]),
                ExpenseKind.ADVERTISING: _kopecks(item["accruals"]["advertising"]),
            },
            payload=item,
        )
        for item in answer["postings"]
    ]
    totals = answer["totals"]
    return Report(
        operations=operations, expected_count=totals["count"], expected_revenue=_kopecks(totals["seller_amount"])
    )


def _parse_wildberries(answer: dict[str, Any]) -> Report:
    operations = [
        MarketplaceOperation(
            external_id=str(item["rrdId"]),
            external_sku=str(item["nmId"]),
            sold_on=date.fromisoformat(item["saleDt"]),
            quantity=item["quantity"],
            unit_price=_kopecks(item["retailPrice"]),
            expenses={
                ExpenseKind.COMMISSION: _kopecks(item["commission"]),
                ExpenseKind.LOGISTICS: _kopecks(item["deliveryService"]),
                ExpenseKind.ADVERTISING: _kopecks(item["promotion"]),
            },
            payload=item,
        )
        for item in answer["rows"]
    ]
    return Report(
        operations=operations,
        expected_count=answer["rowsTotal"],
        expected_revenue=_kopecks(answer["retailAmountTotal"]),
    )


_PARSERS: dict[str, Callable[[dict[str, Any]], Report]] = {"ozon": _parse_ozon, "wb": _parse_wildberries}


class MockClient:
    """A client that answers from a file instead of the network.

    Attributes:
        marketplace_code: Code of the marketplace.
    """

    def __init__(self, marketplace_code: str, scenario: str) -> None:
        """Choose the answer.

        Args:
            marketplace_code: `ozon` or `wb`.
            scenario: `initial` is the report as it was first; `corrected` is the same period after the marketplace
                has changed it.
        """
        self.marketplace_code = marketplace_code
        self._path = _FIXTURES / f"{marketplace_code}_{scenario}.json"

    def fetch(self, date_from: date, date_to: date) -> Report:
        """Return the saved report. It covers one fixed period, so the dates are not used."""
        return _PARSERS[self.marketplace_code](json.loads(self._path.read_text(encoding="utf-8")))
