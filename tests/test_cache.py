import json

import pytest

from conftest import month_payload, utc
from listenbrainz_stats.activity import ListeningActivity
from listenbrainz_stats.cache import CACHE_VERSION, StatsCache, default_cache_dir


def activity():
    return ListeningActivity.from_payload(month_payload({(2026, 1): 5}, until=utc(2026, 9, 16)))


def test_default_cache_dir(tmp_path):
    assert default_cache_dir({"LISTENBRAINZ_STATS_CACHE_DIR": str(tmp_path)}) == tmp_path
    assert default_cache_dir({"XDG_CACHE_HOME": str(tmp_path)}) == tmp_path / "listenbrainz-stats"


def test_file_round_trip(tmp_path):
    cache = StatsCache.load(tmp_path, "RJ")
    cache.put_month(2026, 1, 5)
    cache.put_activity("this_year", activity(), utc(2026, 12, 28, 12))
    cache.save()

    data = json.loads((tmp_path / "rj.json").read_text())
    assert data["version"] == CACHE_VERSION
    assert data["months"] == {"2026-01": 5}

    loaded = StatsCache.load(tmp_path, "rj")
    assert loaded.get_month(2026, 1) == 5
    stored, fetched_at = loaded.get_activity("this_year")
    assert stored == activity()
    assert fetched_at == utc(2026, 12, 28, 12)
    assert not loaded.dirty


def test_load_without_reading_starts_empty(tmp_path):
    cache = StatsCache.load(tmp_path, "rj")
    cache.put_month(2026, 1, 5)
    cache.save()

    assert StatsCache.load(tmp_path, "rj", read=False).get_month(2026, 1) is None


def test_save_only_when_dirty(tmp_path):
    StatsCache.load(tmp_path, "rj").save()

    assert not (tmp_path / "rj.json").exists()


def test_unknown_version_or_broken_file_is_ignored(tmp_path):
    (tmp_path / "rj.json").write_text(json.dumps({"version": 99, "months": {"2026-01": 5}}))
    assert StatsCache.load(tmp_path, "rj").get_month(2026, 1) is None

    (tmp_path / "rj.json").write_text("{broken")
    assert StatsCache.load(tmp_path, "rj").get_month(2026, 1) is None


def test_invalid_entries_are_dropped():
    cache = StatsCache.from_dict(
        {
            "months": {"2026-01": 5, "2026-13": 1, "x": 2, "2026-02": None, "2026-03": -1, "2026-04": True},
            "activity": {
                "this_year": {"fetched_at": "2026-12-28T12:00:00+00:00", "payload": activity().to_dict()},
                "all_time": {"fetched_at": "not a date", "payload": {}},
                "naive": {"fetched_at": "2026-12-28T12:00:00", "payload": activity().to_dict()},
                "broken": {"fetched_at": "2026-12-28T12:00:00+00:00", "payload": None},
            },
        }
    )

    assert cache.as_dict()["months"] == {"2026-01": 5}
    assert list(cache.as_dict()["activity"]) == ["this_year"]


def test_from_dict_accepts_nothing():
    assert StatsCache.from_dict(None).as_dict()["months"] == {}


def test_put_month_refuses_missing_values():
    cache = StatsCache()

    with pytest.raises(ValueError):
        cache.put_month(2026, 1, None)
    assert not cache.dirty


def test_dirty_only_on_change():
    cache = StatsCache.from_dict({"months": {"2026-01": 5}})

    cache.put_month(2026, 1, 5)
    assert not cache.dirty
    cache.put_month(2026, 1, 6)
    assert cache.dirty


def test_dict_round_trip():
    cache = StatsCache()
    cache.put_month(2025, 12, 9)
    cache.put_activity("all_time", activity(), utc(2026, 12, 28))

    copy = StatsCache.from_dict(json.loads(json.dumps(cache.as_dict())))

    assert copy.as_dict() == cache.as_dict()
