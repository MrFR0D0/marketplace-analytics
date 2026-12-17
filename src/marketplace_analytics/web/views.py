"""Preparation of data for the pages: what a template should not calculate itself."""

from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import urlencode

from marketplace_analytics.inventory.models import ExpenseKind
from marketplace_analytics.reporting.service import Figures, ReportFilter

EXPENSE_NAMES = {
    ExpenseKind.COMMISSION: "Комиссия",
    ExpenseKind.LOGISTICS: "Логистика",
    ExpenseKind.ADVERTISING: "Реклама",
}

# Figures that can be opened to see the operations behind them: the title and how the figure is calculated.
METRICS = {
    "revenue": ("Выручка", "Количество × цена продажи"),
    "cost": ("Себестоимость", "Количество × цена закупки тех партий, которые поступили раньше (FIFO)"),
    "commission": ("Комиссия", "Комиссия площадки по каждой продаже"),
    "logistics": ("Логистика", "Доставка по каждой продаже"),
    "advertising": ("Реклама", "Реклама, отнесённая к продаже"),
    "expenses": ("Расходы площадок", "Комиссия + логистика + реклама"),
    "profit": ("Прибыль", "Выручка − себестоимость − расходы площадок"),
}


def build_url(path: str, filters: ReportFilter, **changes: int | str | date | None) -> str:
    """Build a link that keeps the current filter, with some of its values changed."""
    values = {
        "date_from": filters.date_from,
        "date_to": filters.date_to,
        "product_id": filters.product_id,
        "marketplace_code": filters.marketplace_code,
    } | changes
    query = urlencode({name: value for name, value in values.items() if value is not None})
    return f"{path}?{query}" if query else path


@dataclass(frozen=True, slots=True)
class Preset:
    """A ready-made period."""

    name: str
    date_from: date | None
    date_to: date | None


def get_presets(today: date) -> list[Preset]:
    """Return the periods an owner asks about most often."""
    month_start = today.replace(day=1)
    previous_month_end = month_start - timedelta(days=1)
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    return [
        Preset("Всё время", None, None),
        Preset("Вчера", today - timedelta(days=1), today - timedelta(days=1)),
        Preset("7 дней", today - timedelta(days=6), today),
        Preset("Этот месяц", month_start, next_month - timedelta(days=1)),
        Preset("Прошлый месяц", previous_month_end.replace(day=1), previous_month_end),
    ]


@dataclass(frozen=True, slots=True)
class Step:
    """A step from revenue to profit. `left` and `width` place its bar, in percent of the chart."""

    metric: str
    name: str
    amount: int
    role: str
    left: float
    width: float


def build_steps(figures: Figures) -> list[Step]:
    """Show how revenue becomes profit: every cost starts where the previous one ended."""
    costs = [
        ("cost", "Себестоимость товара", figures.cost),
        ("commission", "Комиссия", figures.commission),
        ("logistics", "Логистика", figures.logistics),
        ("advertising", "Реклама", figures.advertising),
    ]
    low = min(0, figures.profit)
    scale = (figures.revenue - low) or 1

    def place(start: int, end: int) -> tuple[float, float]:
        return (min(start, end) - low) / scale * 100, abs(end - start) / scale * 100

    steps = [Step("revenue", "Выручка", figures.revenue, "income", *place(0, figures.revenue))]
    level = figures.revenue
    for metric, name, amount in costs:
        steps.append(Step(metric, name, -amount, "spent", *place(level, level - amount)))
        level -= amount
    name, role = ("Прибыль", "profit") if figures.profit >= 0 else ("Убыток", "loss")
    steps.append(Step("profit", name, figures.profit, role, *place(0, figures.profit)))
    return steps


def find_largest_expense(figures: Figures) -> tuple[ExpenseKind, int]:
    """Return the kind of expenses that takes the most money."""
    amounts = {kind: int(getattr(figures, kind.value)) for kind in ExpenseKind}
    kind = max(amounts, key=lambda name: amounts[name])
    return kind, amounts[kind]
