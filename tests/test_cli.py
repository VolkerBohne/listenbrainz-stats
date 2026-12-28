import json

import pytest

from conftest import SCREENSHOT_YEARS, FakeClient, month_payload, utc, year_payload
from listenbrainz_stats import cli
from listenbrainz_stats.api import ListenBrainzError


@pytest.fixture
def fake(monkeypatch):
    instances = []

    def factory(username, token=None):
        client = FakeClient(
            username=username,
            this_year=month_payload({(2026, 1): 5}, until=utc(2026, 9, 16)),
            all_time=year_payload(SCREENSHOT_YEARS, until=utc(2026, 12, 27)),
        )
        client.token = token
        instances.append(client)
        return client

    monkeypatch.setattr(cli, "ListenBrainzClient", factory)
    return instances


def run(capsys, argv, env):
    code = cli.main(argv, env)
    out, err = capsys.readouterr()
    return code, out, err


def test_prints_json(fake, capsys, tmp_path):
    code, out, err = run(capsys, [], {"LISTENBRAINZ_USERNAME": "rj", "LISTENBRAINZ_STATS_CACHE_DIR": str(tmp_path)})

    assert code == 0
    data = json.loads(out)
    assert data["username"] == "rj"
    assert data["listens_per_year"] == 4275
    assert set(data["months"]) >= {"January", "December"}
    assert "requests: 3" in err


def test_second_run_uses_cache_file(fake, capsys, tmp_path):
    env = {"LISTENBRAINZ_USERNAME": "rj", "LISTENBRAINZ_STATS_CACHE_DIR": str(tmp_path)}
    run(capsys, [], env)

    code, _, err = run(capsys, [], env)

    assert code == 0
    assert fake[-1].requests == ["listen-count"]
    assert "requests: 1" in err


def test_refresh_requests_everything_again(fake, capsys, tmp_path):
    env = {"LISTENBRAINZ_USERNAME": "rj", "LISTENBRAINZ_STATS_CACHE_DIR": str(tmp_path)}
    run(capsys, [], env)

    run(capsys, ["--refresh"], env)

    assert fake[-1].requests == ["listen-count", "this_year", "all_time"]


def test_no_cache_writes_nothing(fake, capsys, tmp_path):
    run(capsys, ["--no-cache"], {"LISTENBRAINZ_USERNAME": "rj", "LISTENBRAINZ_STATS_CACHE_DIR": str(tmp_path)})

    assert list(tmp_path.iterdir()) == []


def test_user_option_and_token(fake, capsys, tmp_path):
    run(capsys, ["--user", "other", "--no-cache"], {"LISTENBRAINZ_TOKEN": " abc "})

    assert fake[0].username == "other"
    assert fake[0].token == "abc"
    assert "validate-token" not in fake[0].requests


def test_missing_username_exits_2(capsys):
    code, _, err = run(capsys, [], {})

    assert code == 2
    assert "LISTENBRAINZ_USERNAME" in err


def test_api_error_exits_1(monkeypatch, capsys):
    class Broken(FakeClient):
        def get_listen_count(self):
            raise ListenBrainzError("ListenBrainz error 404: Cannot find user: x", 404)

    monkeypatch.setattr(cli, "ListenBrainzClient", lambda username, token=None: Broken(username=username))

    code, _, err = run(capsys, ["--no-cache"], {"LISTENBRAINZ_USERNAME": "x"})

    assert code == 1
    assert "Cannot find user" in err
