"""Parse and evaluate ListenBrainz listening-activity statistics."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from .api import ListenBrainzError

# ListenBrainz accepts listens with old timestamps (imports) at any time, so no
# month is ever truly final. Counts are cached once the statistics' cut-off lies
# this far past the month's end; --refresh or re-adding the integration resets.
SETTLE_PERIOD = timedelta(days=14)


def month_start(year: int, month: int) -> datetime:
    return datetime(year, month, 1, tzinfo=timezone.utc)


def month_end(year: int, month: int) -> datetime:
    if month == 12:
        return month_start(year + 1, 1)
    return month_start(year, month + 1)


@dataclass(frozen=True)
class ActivityEntry:
    from_ts: int
    to_ts: int
    count: int | None


@dataclass(frozen=True)
class ListeningActivity:
    """One listening-activity response: cut-off, calculation time and entries."""

    range: str
    last_updated: int
    from_ts: int
    to_ts: int
    entries: tuple[ActivityEntry, ...]

    @classmethod
    def from_payload(cls, payload: Any) -> ListeningActivity:
        """Build from the ``payload`` object of the API response.

        A ``listen_count`` that is null or not a non-negative integer becomes
        ``None``: missing values stay missing and are never replaced by 0.
        """
        if not isinstance(payload, dict):
            raise ListenBrainzError("ListenBrainz statistics response has no payload")
        try:
            head = {
                key: _require_int(payload.get(key))
                for key in ("last_updated", "from_ts", "to_ts")
            }
        except (TypeError, ValueError) as exc:
            raise ListenBrainzError(
                "ListenBrainz statistics response is missing its time range"
            ) from exc

        raw_entries = payload.get("listening_activity")
        if raw_entries is None:
            raw_entries = []
        if not isinstance(raw_entries, list):
            raise ListenBrainzError("ListenBrainz statistics response has no activity list")

        entries = []
        for raw in raw_entries:
            if not isinstance(raw, dict):
                continue
            try:
                from_ts = _require_int(raw.get("from_ts"))
                to_ts = _require_int(raw.get("to_ts"))
            except (TypeError, ValueError):
                continue
            count = raw.get("listen_count")
            entries.append(ActivityEntry(from_ts, to_ts, count if _is_count(count) else None))

        return cls(
            range=str(payload.get("range") or ""),
            entries=tuple(entries),
            **head,
        )

    @property
    def until(self) -> datetime:
        """Cut-off of the data: listens after this moment are not counted."""
        return datetime.fromtimestamp(self.to_ts, tz=timezone.utc)

    @property
    def updated(self) -> datetime:
        """When ListenBrainz calculated these statistics."""
        return datetime.fromtimestamp(self.last_updated, tz=timezone.utc)

    def month_counts(self, year: int) -> dict[int, int | None]:
        """Count per UTC month of ``year``; months without an entry are None."""
        by_start = {entry.from_ts: entry.count for entry in self.entries}
        return {
            month: by_start.get(int(month_start(year, month).timestamp()))
            for month in range(1, 13)
        }

    def year_counts(self) -> dict[int, int | None]:
        """Count per UTC year, from the first year with listens to the cut-off.

        ``all_time`` statistics also list years with 0 listens before the first
        listen; like listenbrainz.org, the result starts at the first year with
        listens. Later years without an entry are None, not 0.
        """
        by_year: dict[int, int | None] = {}
        for entry in self.entries:
            start = datetime.fromtimestamp(entry.from_ts, tz=timezone.utc)
            if (start.month, start.day, start.hour, start.minute, start.second) == (
                1, 1, 0, 0, 0
            ):
                by_year[start.year] = entry.count
        with_listens = [year for year, count in by_year.items() if count]
        if not with_listens:
            return {}
        last_year = max(max(by_year), self.until.year)
        return {year: by_year.get(year) for year in range(min(with_listens), last_year + 1)}

    def is_final(self, year: int, month: int, settle: timedelta = SETTLE_PERIOD) -> bool:
        """Whether the statistics cover the month completely, plus a settle period."""
        return self.until >= month_end(year, month) + settle

    def to_dict(self) -> dict[str, Any]:
        """The API payload this was parsed from, minus unused fields."""
        return {
            "range": self.range,
            "last_updated": self.last_updated,
            "from_ts": self.from_ts,
            "to_ts": self.to_ts,
            "listening_activity": [
                {"from_ts": e.from_ts, "to_ts": e.to_ts, "listen_count": e.count}
                for e in self.entries
            ],
        }

    @classmethod
    def from_dict(cls, data: Any) -> ListeningActivity:
        return cls.from_payload(data)


def _require_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"expected an integer, got {value!r}")
    return value


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0
