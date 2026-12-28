"""Collect everything the sensors show with as few requests as possible."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from .activity import ListeningActivity
from .cache import StatsCache

if TYPE_CHECKING:
    from .api import ListenBrainzClient

# The statistics are recalculated on the server at most daily, so a stored
# response is reused for this long before it is requested again.
THIS_YEAR_MAX_AGE = timedelta(hours=12)
# Yearly bars change slowly; the current year's bar lags by up to a day.
ALL_TIME_MAX_AGE = timedelta(hours=24)


@dataclass(frozen=True)
class ListenStats:
    username: str
    total_listens: int
    year: int
    months: dict[int, int | None]
    year_listens: int | None
    years: dict[int, int | None]
    listens_per_year: int | None
    months_until: datetime | None
    months_updated: datetime | None
    years_until: datetime | None
    years_updated: datetime | None

    def as_json(self) -> dict[str, Any]:
        """JSON-ready form: missing values are null, moments ISO 8601."""
        from .stats import month_names

        def iso(moment: datetime | None) -> str | None:
            return moment.isoformat() if moment is not None else None

        return {
            "username": self.username,
            "total_listens": self.total_listens,
            "year": self.year,
            "year_listens": self.year_listens,
            "months": month_names(self.months),
            "months_until": iso(self.months_until),
            "months_updated": iso(self.months_updated),
            "listens_per_year": self.listens_per_year,
            "years": {str(year): count for year, count in self.years.items()},
            "years_until": iso(self.years_until),
            "years_updated": iso(self.years_updated),
        }


def collect_stats(
    client: ListenBrainzClient,
    *,
    cache: StatsCache | None = None,
    now: datetime | None = None,
    refresh: bool = False,
    this_year_max_age: timedelta = THIS_YEAR_MAX_AGE,
    all_time_max_age: timedelta = ALL_TIME_MAX_AGE,
) -> ListenStats:
    """Fetch the live total, this year's months and the yearly totals.

    Costs one request (``listen-count``) while the stored statistics are fresh,
    plus one per statistics range that has to be requested again. Values the
    statistics do not provide are None. ``cache`` is updated; the caller saves.
    """
    now = now or datetime.now(timezone.utc)
    cache = cache if cache is not None else StatsCache()
    year = now.year

    total = client.get_listen_count()

    # Months of the current year.
    cached_months = {
        month: None if refresh else cache.get_month(year, month)
        for month in range(1, now.month + 1)
    }
    if all(value is not None for value in cached_months.values()):
        stored = None if refresh else cache.get_activity("this_year")
        month_activity = stored[0] if stored else None
    else:
        month_activity = _activity(
            client, cache, "this_year", now, this_year_max_age, refresh
        )

    from_stats = month_activity.month_counts(year) if month_activity else {}
    months: dict[int, int | None] = {}
    for month in range(1, 13):
        if month > now.month:
            months[month] = None
            continue
        value = cached_months[month]
        if value is None:
            value = from_stats.get(month)
            if (
                value is not None
                and month_activity is not None
                and month_activity.is_final(year, month)
            ):
                cache.put_month(year, month, value)
        months[month] = value

    known_months = [value for value in months.values() if value is not None]

    # Yearly totals.
    year_activity = _activity(client, cache, "all_time", now, all_time_max_age, refresh)
    years = year_activity.year_counts() if year_activity else {}
    # Like listenbrainz.org: only years with listens count, rounded up.
    active_years = sum(1 for value in years.values() if value)

    return ListenStats(
        username=client.username,
        total_listens=total,
        year=year,
        months=months,
        year_listens=sum(known_months) if known_months else None,
        years=years,
        listens_per_year=math.ceil(total / active_years) if active_years else None,
        months_until=month_activity.until if month_activity else None,
        months_updated=month_activity.updated if month_activity else None,
        years_until=year_activity.until if year_activity else None,
        years_updated=year_activity.updated if year_activity else None,
    )


def _activity(
    client: ListenBrainzClient,
    cache: StatsCache,
    range_: str,
    now: datetime,
    max_age: timedelta,
    refresh: bool,
) -> ListeningActivity | None:
    """The stored response if it is fresh enough, otherwise a new request.

    A 204 (statistics not calculated) is not stored and yields None.
    """
    stored = None if refresh else cache.get_activity(range_)
    if stored is not None:
        activity, fetched_at = stored
        if timedelta(0) <= now - fetched_at < max_age:
            return activity

    activity = client.get_listening_activity(range_)
    if activity is not None:
        cache.put_activity(range_, activity, now)
    return activity
