from __future__ import annotations

from calendar import month_name

MONTHS = tuple(month_name[1:])


def month_names(counts: dict[int, int | None]) -> dict[str, int | None]:
    """Map month numbers 1-12 to English month names, keeping missing values."""
    return {MONTHS[month - 1]: counts.get(month) for month in range(1, 13)}
