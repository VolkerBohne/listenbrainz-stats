from datetime import timedelta

from helpers import SCREENSHOT_TOTAL, SCREENSHOT_YEARS, FakeClient, month_payload, utc, year_payload
from listenbrainz_stats.activity import ListeningActivity
from listenbrainz_stats.cache import StatsCache
from listenbrainz_stats.service import collect_stats

NOW = utc(2026, 12, 28, 12)
CUT_OFF = utc(2026, 9, 16)


def this_year(until=CUT_OFF):
    counts = {(2025, month): 50 for month in range(1, 13)}
    counts.update({(2026, month): 10 * month for month in range(1, 10)})
    return month_payload(counts, until=until)


def all_time(until=utc(2026, 12, 27)):
    return year_payload(SCREENSHOT_YEARS, until=until)


def client(**kwargs):
    kwargs.setdefault("this_year", this_year())
    kwargs.setdefault("all_time", all_time())
    return FakeClient(**kwargs)


def warm_cache(age_this_year, age_all_time):
    cache = StatsCache()
    cache.put_activity("this_year", ListeningActivity.from_payload(this_year()), NOW - age_this_year)
    cache.put_activity("all_time", ListeningActivity.from_payload(all_time()), NOW - age_all_time)
    return cache


def test_empty_cache_costs_three_requests():
    fake = client()

    stats = collect_stats(fake, cache=StatsCache(), now=NOW)

    assert fake.requests == ["listen-count", "this_year", "all_time"]
    assert stats.total_listens == SCREENSHOT_TOTAL
    assert stats.year == 2026


def test_fresh_stored_statistics_cost_one_request():
    fake = client()

    collect_stats(fake, cache=warm_cache(timedelta(hours=11), timedelta(hours=23)), now=NOW)

    assert fake.requests == ["listen-count"]


def test_this_year_older_than_12_hours_is_requested_again():
    fake = client()

    collect_stats(fake, cache=warm_cache(timedelta(hours=13), timedelta(hours=23)), now=NOW)

    assert fake.requests == ["listen-count", "this_year"]


def test_both_expired_cost_three_requests():
    fake = client()

    collect_stats(fake, cache=warm_cache(timedelta(hours=13), timedelta(hours=25)), now=NOW)

    assert fake.requests == ["listen-count", "this_year", "all_time"]


def test_stored_response_from_the_future_is_not_trusted():
    fake = client()

    collect_stats(fake, cache=warm_cache(-timedelta(hours=1), timedelta(hours=1)), now=NOW)

    assert fake.requests == ["listen-count", "this_year"]


def test_refresh_ignores_cache():
    fake = client()
    cache = warm_cache(timedelta(hours=1), timedelta(hours=1))
    cache.put_month(2026, 1, 999)

    stats = collect_stats(fake, cache=cache, now=NOW, refresh=True)

    assert fake.requests == ["listen-count", "this_year", "all_time"]
    assert stats.months[1] == 10


def test_months_after_cut_off_stay_empty_and_only_final_months_are_cached():
    cache = StatsCache()

    stats = collect_stats(client(), cache=cache, now=NOW)

    assert [stats.months[m] for m in range(1, 10)] == [10 * m for m in range(1, 10)]
    assert stats.months[10] is None and stats.months[11] is None and stats.months[12] is None
    assert stats.year_listens == sum(10 * m for m in range(1, 10))
    assert stats.months_until == CUT_OFF
    cached = cache.as_dict()["months"]
    assert "2026-08" in cached  # cut-off 16 Sep >= 31 Aug + 14 days
    assert "2026-09" not in cached  # counted only up to the cut-off
    assert len(cached) == 8


def test_future_months_are_empty():
    stats = collect_stats(client(), cache=StatsCache(), now=utc(2026, 3, 10))

    assert stats.months[4] is None
    assert stats.months[3] == 30


def test_fully_cached_months_need_no_this_year_request():
    now = utc(2026, 5, 20)
    cache = StatsCache()
    for month in range(1, 6):
        cache.put_month(2026, month, month)
    fake = client()

    stats = collect_stats(fake, cache=cache, now=now)

    assert "this_year" not in fake.requests
    assert stats.year_listens == 15


def test_cached_months_win_over_statistics():
    cache = StatsCache()
    cache.put_month(2026, 2, 7)

    stats = collect_stats(client(), cache=cache, now=NOW)

    assert stats.months[2] == 7


def test_null_counts_are_neither_counted_nor_cached():
    payload = month_payload({(2026, 1): None, (2026, 2): 4}, until=utc(2026, 9, 16))
    cache = StatsCache()

    stats = collect_stats(client(this_year=payload), cache=cache, now=NOW)

    assert stats.months[1] is None
    assert stats.year_listens == 4
    assert cache.get_month(2026, 1) is None


def test_no_statistics_yet():
    cache = StatsCache()

    stats = collect_stats(client(this_year=None, all_time=None), cache=cache, now=NOW)

    assert all(value is None for value in stats.months.values())
    assert stats.year_listens is None
    assert stats.years == {}
    assert stats.listens_per_year is None
    assert stats.months_until is None and stats.years_until is None
    assert cache.as_dict()["months"] == {} and cache.as_dict()["activity"] == {}


def test_listens_per_year_from_screenshot():
    stats = collect_stats(client(), cache=StatsCache(), now=NOW)

    assert stats.years == SCREENSHOT_YEARS
    assert stats.listens_per_year == 4275


def test_listens_per_year_uses_live_total():
    stats = collect_stats(client(total=SCREENSHOT_TOTAL + 180), cache=StatsCache(), now=NOW)

    assert stats.listens_per_year == 4285  # ceil(77113 / 18)


def test_listens_per_year_ignores_years_without_listens():
    payload = year_payload({2010: 10, 2011: 0, 2012: None, 2013: 10}, until=utc(2013, 6, 1))

    stats = collect_stats(client(total=21, all_time=payload), cache=StatsCache(), now=NOW)

    assert stats.years == {2010: 10, 2011: 0, 2012: None, 2013: 10}
    assert stats.listens_per_year == 11  # ceil(21 / 2): 2011 and 2012 do not count


def test_new_year_reads_previous_year_from_same_response():
    stats = collect_stats(client(), cache=StatsCache(), now=utc(2027, 1, 3))

    assert stats.year == 2027
    assert all(value is None for value in stats.months.values())


def test_works_without_cache():
    fake = client()

    stats = collect_stats(fake, now=NOW)

    assert stats.months[1] == 10


def test_as_json():
    data = collect_stats(client(), cache=StatsCache(), now=NOW).as_json()

    assert data["months"]["January"] == 10
    assert data["months"]["October"] is None
    assert data["years"]["2009"] == 52
    assert data["months_until"] == "2026-09-16T00:00:00+00:00"
    assert data["listens_per_year"] == 4275
