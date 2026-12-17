"""Checks of the data typed by a person. All problems are collected at once and explained next to the fields."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from marketplace_analytics.inventory.models import ExpenseKind

MAX_QUANTITY = 1_000_000
MAX_RUBLES = 100_000_000
NEW_PRODUCT = "new"


@dataclass
class Form:
    """Typed values and the errors found in them."""

    values: Mapping[str, str]
    errors: dict[str, str] = field(default_factory=dict)

    def text(self, name: str) -> str:
        """Return a value without spaces around it."""
        return self.values.get(name, "").strip()

    def quantity(self, name: str) -> int:
        """Read a whole positive number."""
        raw = "".join(self.text(name).split())
        if not (raw.isascii() and raw.isdigit()) or not 0 < int(raw[:10]) <= MAX_QUANTITY or len(raw) > 10:
            self.errors[name] = "Укажите целое число от 1 до 1 000 000."
            return 0
        return int(raw)

    def money(self, name: str, *, required: bool = True) -> int:
        """Read an amount in rubles (`1500`, `1 500,50`) and return it in kopecks."""
        raw = "".join(self.text(name).split()).replace(",", ".")
        if not raw and not required:
            return 0
        try:
            amount = Decimal(raw)
        except InvalidOperation:
            amount = Decimal(-1)
        if not amount.is_finite() or not 0 <= amount <= MAX_RUBLES:
            self.errors[name] = "Укажите сумму в рублях, например 1500 или 1500,50."
            return 0
        if amount * 100 != int(amount * 100):
            self.errors[name] = "В сумме может быть не больше двух знаков после запятой."
            return 0
        return int(amount * 100)

    def day(self, name: str, today: date) -> date:
        """Read a date. Tomorrow is allowed, because the person may live east of the business time zone."""
        try:
            day = date.fromisoformat(self.text(name))
        except ValueError:
            self.errors[name] = "Укажите дату."
            return today
        if day > today + timedelta(days=1):
            self.errors[name] = "Дата ещё не наступила."
        elif day.year < 2000:
            self.errors[name] = "Проверьте год."
        return day

    def choice(self, name: str, allowed: set[str], message: str) -> str:
        """Read a value from a list."""
        value = self.text(name)
        if value not in allowed:
            self.errors[name] = message
        return value

    def expenses(self) -> dict[ExpenseKind, int]:
        """Read the expenses of a sale; an empty field means zero."""
        return {kind: self.money(kind.value, required=False) for kind in ExpenseKind}
