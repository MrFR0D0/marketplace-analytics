"""How numbers, dates and periods look in the interface."""

import json
from calendar import monthrange
from datetime import date

from marketplace_analytics.reporting.service import ReportFilter

_NBSP = "\u00a0"
_MINUS = "\u2212"
_MONTHS = (
    ("январь", "января"),
    ("февраль", "февраля"),
    ("март", "марта"),
    ("апрель", "апреля"),
    ("май", "мая"),
    ("июнь", "июня"),
    ("июль", "июля"),
    ("август", "августа"),
    ("сентябрь", "сентября"),
    ("октябрь", "октября"),
    ("ноябрь", "ноября"),
    ("декабрь", "декабря"),
)


def format_money(kopecks: int) -> str:
    """Format an amount: `1 610 ₽`, or `1 610,50 ₽` when there are kopecks."""
    rubles, rest = divmod(abs(kopecks), 100)
    sign = _MINUS if kopecks < 0 else ""
    fraction = f",{rest:02d}" if rest else ""
    return f"{sign}{rubles:,}".replace(",", _NBSP) + f"{fraction}{_NBSP}₽"


def format_number(value: int) -> str:
    """Format a quantity with separated thousands."""
    return f"{value:,}".replace(",", _NBSP)


def format_percent(share: float | None) -> str:
    """Format a share as a percentage; an undefined share becomes a dash."""
    if share is None:
        return "–"
    return f"{share * 100:.1f}".replace(".", ",").replace("-", _MINUS) + f"{_NBSP}%"


def format_date(day: date) -> str:
    """Format a date as `05.12.2026`."""
    return f"{day:%d.%m.%Y}"


def describe_period(filters: ReportFilter) -> str:
    """Describe a period in words, to start a sentence with: `За декабрь 2026`, `За 6 декабря 2026`."""
    start, end = filters.date_from, filters.date_to
    if start is None:
        return f"По {format_date(end)}" if end else "За всё время"
    if end is None:
        return f"С {format_date(start)}"
    if start == end:
        return f"За {start.day} {_MONTHS[start.month - 1][1]} {start.year}"
    last_day = monthrange(start.year, start.month)[1]
    if start.day == 1 and end == start.replace(day=last_day):
        return f"За {_MONTHS[start.month - 1][0]} {start.year}"
    return f"С {format_date(start)} по {format_date(end)}"


def format_json(text: str) -> str:
    """Format a saved answer of a marketplace so that a person can read it."""
    return json.dumps(json.loads(text), ensure_ascii=False, indent=2)
