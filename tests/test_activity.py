import pytest

from conftest import SCREENSHOT_YEARS, month_payload, ts, utc, year_payload
from listenbrainz_stats.activity import ListeningActivity
from listenbrainz_stats.api import ListenBrainzError


def two_years(until):
    counts = {(2025, month): 100 + month for month in range(1, 13)}
    counts.update({(2026, month): month for month in range(1, 10)})
    return month_payload(counts, until=until)


def test_month_counts_for_current_and_previous_year():
    activity = ListeningActivity.from_payload(two_years(utc(2026, 9, 16)))

    assert activity.month_counts(2025) == {month: 100 + month for month in range(1, 13)}
    current = activity.month_counts(2026)
    assert [current[month] for month in range(1, 10)] == list(range(1, 10))
    assert current[10] is None and current[12] is None


@pytest.mark.parametrize("value", [None, "5", -1, 1.5, True])
def test_invalid_count_becomes_none(value):
    activity = ListeningActivity.from_payload(
        month_payload({(2026, 1): value}, until=utc(2026, 2, 1))
    )

    assert activity.month_counts(2026)[1] is None


def test_zero_is_kept():
    activity = ListeningActivity.from_payload(month_payload({(2026, 1): 0}, until=utc(2026, 2, 1)))

    assert activity.month_counts(2026)[1] == 0


def test_broken_entries_are_dropped():
    payload = month_payload({(2026, 1): 5}, until=utc(2026, 2, 1))
    payload["listening_activity"] += ["junk", {"from_ts": "x", "to_ts": 1, "listen_count": 3}]

    activity = ListeningActivity.from_payload(payload)

    assert len(activity.entries) == 1


@pytest.mark.parametrize("payload", [None, [], {"to_ts": 1, "from_ts": 1}, {"last_updated": 1, "from_ts": 1, "to_ts": 1, "listening_activity": {}}])
def test_broken_payload_is_an_error(payload):
    with pytest.raises(ListenBrainzError):
        ListeningActivity.from_payload(payload)


def test_until_and_updated():
    activity = ListeningActivity.from_payload(
        month_payload({(2026, 1): 5}, until=utc(2026, 9, 16), updated=utc(2026, 9, 16, 5, 33, 7))
    )

    assert activity.until == utc(2026, 9, 16)
    assert activity.updated == utc(2026, 9, 16, 5, 33, 7)


def test_is_final_needs_cut_off_14_days_past_month_end():
    activity = ListeningActivity.from_payload(two_years(utc(2026, 9, 16)))

    assert activity.is_final(2026, 7)
    assert activity.is_final(2026, 8)  # 31 Aug + 14 days = 15 Sep 00:00 <= 16 Sep
    assert not activity.is_final(2026, 9)
    boundary = ListeningActivity.from_payload(two_years(utc(2026, 9, 14, 23, 59, 59)))
    assert not boundary.is_final(2026, 8)


def test_year_counts_from_screenshot():
    activity = ListeningActivity.from_payload(year_payload(SCREENSHOT_YEARS, until=utc(2026, 12, 27)))

    assert activity.year_counts() == SCREENSHOT_YEARS


def test_year_counts_drop_leading_zero_years_but_keep_later_zeros():
    activity = ListeningActivity.from_payload(
        year_payload({2002: 0, 2003: 0, 2010: 5, 2011: 0, 2012: 7}, until=utc(2012, 6, 1))
    )

    assert activity.year_counts() == {2010: 5, 2011: 0, 2012: 7}


def test_year_counts_fill_missing_years_with_none_up_to_cut_off():
    activity = ListeningActivity.from_payload(
        year_payload({2010: 5, 2012: None, 2013: 7}, until=utc(2015, 3, 1))
    )

    assert activity.year_counts() == {2010: 5, 2011: None, 2012: None, 2013: 7, 2014: None, 2015: None}


def test_year_counts_without_listens_is_empty():
    activity = ListeningActivity.from_payload(year_payload({2002: 0}, until=utc(2026, 1, 1)))

    assert activity.year_counts() == {}


def test_round_trip():
    activity = ListeningActivity.from_payload(two_years(utc(2026, 9, 16)))

    assert ListeningActivity.from_dict(activity.to_dict()) == activity


def test_month_entries_are_matched_by_start():
    payload = month_payload({(2026, 3): 9}, until=utc(2026, 4, 1))
    payload["listening_activity"][0]["from_ts"] = ts(utc(2026, 3, 2))

    activity = ListeningActivity.from_payload(payload)

    assert activity.month_counts(2026)[3] is None
