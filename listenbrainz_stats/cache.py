"""Cache of final monthly counts and of recent statistics responses.

Home Assistant keeps the cache in its own storage (``from_dict``/``as_dict``);
the test CLI keeps it in a JSON file (``load``/``save``).
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from .activity import ListeningActivity
from .api import ListenBrainzError

CACHE_VERSION = 1
CACHE_DIR_ENV = "LISTENBRAINZ_STATS_CACHE_DIR"
_KEY_PATTERN = re.compile(r"\d{4}-(0[1-9]|1[0-2])")


def default_cache_dir(environ: Mapping[str, str]) -> Path:
    override = environ.get(CACHE_DIR_ENV)
    if override:
        return Path(override).expanduser()
    xdg = environ.get("XDG_CACHE_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".cache"
    return base / "listenbrainz-stats"


class StatsCache:
    """Final monthly counts plus the last statistics response per range."""

    def __init__(
        self,
        months: dict[str, int] | None = None,
        activity: dict[str, tuple[ListeningActivity, datetime]] | None = None,
        *,
        path: Path | None = None,
    ) -> None:
        self.path = path
        self._months = dict(months or {})
        self._activity = dict(activity or {})
        self._dirty = False

    @classmethod
    def from_dict(cls, data: Any, *, path: Path | None = None) -> StatsCache:
        """Build from stored data; invalid entries are dropped."""
        data = data if isinstance(data, dict) else {}
        return cls(_valid_months(data.get("months")), _valid_activity(data.get("activity")), path=path)

    @classmethod
    def load(cls, directory: Path, username: str, *, read: bool = True) -> StatsCache:
        """Open the cache file of ``username``; ``read=False`` starts empty."""
        path = Path(directory) / f"{_safe_name(username)}.json"
        data: Any = None
        if read:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = None
            if not isinstance(data, dict) or data.get("version") != CACHE_VERSION:
                data = None
        return cls.from_dict(data, path=path)

    @property
    def dirty(self) -> bool:
        """Whether anything changed since loading or the last save."""
        return self._dirty

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": CACHE_VERSION,
            "months": dict(sorted(self._months.items())),
            "activity": {
                range_: {"fetched_at": fetched_at.isoformat(), "payload": activity.to_dict()}
                for range_, (activity, fetched_at) in sorted(self._activity.items())
            },
        }

    def get_month(self, year: int, month: int) -> int | None:
        return self._months.get(_key(year, month))

    def put_month(self, year: int, month: int, count: int) -> None:
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError("only final, non-negative counts are cached")
        key = _key(year, month)
        if self._months.get(key) != count:
            self._months[key] = count
            self._dirty = True

    def get_activity(self, range_: str) -> tuple[ListeningActivity, datetime] | None:
        return self._activity.get(range_)

    def put_activity(self, range_: str, activity: ListeningActivity, fetched_at: datetime) -> None:
        self._activity[range_] = (activity, fetched_at)
        self._dirty = True

    def save(self) -> None:
        if not self._dirty or self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(self.as_dict(), indent=2) + "\n", encoding="utf-8")
        os.replace(tmp_path, self.path)
        self._dirty = False


def _valid_months(months: Any) -> dict[str, int]:
    if not isinstance(months, dict):
        return {}
    return {
        key: value
        for key, value in months.items()
        if isinstance(key, str)
        and _KEY_PATTERN.fullmatch(key)
        and isinstance(value, int)
        and not isinstance(value, bool)
        and value >= 0
    }


def _valid_activity(activity: Any) -> dict[str, tuple[ListeningActivity, datetime]]:
    if not isinstance(activity, dict):
        return {}
    valid = {}
    for range_, stored in activity.items():
        if not isinstance(range_, str) or not isinstance(stored, dict):
            continue
        try:
            fetched_at = datetime.fromisoformat(stored["fetched_at"])
            parsed = ListeningActivity.from_dict(stored["payload"])
        except (KeyError, TypeError, ValueError, ListenBrainzError):
            continue
        if fetched_at.tzinfo is None:
            continue
        valid[range_] = (parsed, fetched_at)
    return valid


def _key(year: int, month: int) -> str:
    return f"{year:04d}-{month:02d}"


def _safe_name(username: str) -> str:
    # ListenBrainz finds user names regardless of case.
    return re.sub(r"[^a-z0-9_-]", "_", username.lower()) or "_"
