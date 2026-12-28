"""Payload builders and fakes shared by the library and Home Assistant tests."""

from datetime import datetime, timezone

from listenbrainz_stats.activity import ListeningActivity


def utc(year, month=1, day=1, hour=0, minute=0, second=0):
    return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)


def ts(moment):
    return int(moment.timestamp())


def month_payload(counts, *, until, updated=None, range_="this_year"):
    """A listening-activity payload with one entry per (year, month): count."""
    entries = []
    for (year, month), count in sorted(counts.items()):
        start = utc(year, month)
        end = utc(year + 1, 1) if month == 12 else utc(year, month + 1)
        entries.append(
            {
                "from_ts": ts(start),
                "to_ts": ts(end) - 1,
                "time_range": start.strftime("%B %Y"),
                "listen_count": count,
            }
        )
    return {
        "from_ts": entries[0]["from_ts"] if entries else ts(until),
        "to_ts": ts(until),
        "last_updated": ts(updated or until),
        "range": range_,
        "user_id": "rj",
        "listening_activity": entries,
    }


def year_payload(counts, *, until, updated=None):
    """An all_time listening-activity payload with one entry per year: count."""
    entries = [
        {
            "from_ts": ts(utc(year)),
            "to_ts": ts(utc(year + 1)) - 1,
            "time_range": str(year),
            "listen_count": count,
        }
        for year, count in sorted(counts.items())
    ]
    return {
        "from_ts": entries[0]["from_ts"] if entries else 0,
        "to_ts": ts(until),
        "last_updated": ts(updated or until),
        "range": "all_time",
        "user_id": "rj",
        "listening_activity": entries,
    }


# Yearly counts of the reference screenshot docs/listenbrainz-alltime.png:
# 18 years, 76,933 listens, 4,275 listens per year (rounded up).
SCREENSHOT_YEARS = {
    2009: 52, 2010: 8380, 2011: 5960, 2012: 9350, 2013: 5740, 2014: 3310,
    2015: 3150, 2016: 2650, 2017: 1990, 2018: 3210, 2019: 4210, 2020: 3640,
    2021: 4540, 2022: 4050, 2023: 5310, 2024: 4060, 2025: 2120, 2026: 5211,
}
SCREENSHOT_TOTAL = 76933


class FakeClient:
    """Stands in for ListenBrainzClient and records every request."""

    def __init__(self, *, total=SCREENSHOT_TOTAL, this_year=None, all_time=None, username="rj"):
        self.username = username
        self.total = total
        self.payloads = {"this_year": this_year, "all_time": all_time}
        self.requests = []

    @property
    def request_count(self):
        return len(self.requests)

    def get_listen_count(self):
        self.requests.append("listen-count")
        return self.total

    def get_listening_activity(self, range_):
        self.requests.append(range_)
        payload = self.payloads[range_]
        return None if payload is None else ListeningActivity.from_payload(payload)
