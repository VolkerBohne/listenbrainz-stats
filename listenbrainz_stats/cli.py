"""Test CLI: print exactly the data the Home Assistant sensors get, as JSON."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence

from .api import ListenBrainzClient, ListenBrainzError
from .cache import StatsCache, default_cache_dir
from .env import merge_dotenv
from .service import collect_stats


class ConfigError(Exception):
    """Raised when required configuration is missing."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="listenbrainz-stats",
        description=(
            "Print the ListenBrainz stats the Home Assistant integration shows, "
            "as JSON. Meant for testing."
        ),
        epilog=(
            "Environment variables (or ./.env): LISTENBRAINZ_USERNAME, optional "
            "LISTENBRAINZ_TOKEN and LISTENBRAINZ_STATS_CACHE_DIR."
        ),
    )
    parser.add_argument("--user", help="ListenBrainz user name (defaults to LISTENBRAINZ_USERNAME)")
    cache_group = parser.add_mutually_exclusive_group()
    cache_group.add_argument(
        "--refresh",
        action="store_true",
        help="ignore cached months and statistics and request them again",
    )
    cache_group.add_argument(
        "--no-cache", action="store_true", help="neither read nor write the cache file"
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    environ: Mapping[str, str] | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    env = merge_dotenv(os.environ) if environ is None else environ

    try:
        username = (args.user or env.get("LISTENBRAINZ_USERNAME") or "").strip()
        if not username:
            raise ConfigError(
                "Missing required configuration: LISTENBRAINZ_USERNAME (or --user). "
                "See .env.example."
            )
        # The token is sent but not validated: that would cost a request on
        # every run, and read endpoints ignore an invalid token anyway.
        token = (env.get("LISTENBRAINZ_TOKEN") or "").strip() or None
        client = ListenBrainzClient(username, token)
        cache = (
            None
            if args.no_cache
            else StatsCache.load(default_cache_dir(env), username, read=not args.refresh)
        )
        stats = collect_stats(client, cache=cache, refresh=args.refresh)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ListenBrainzError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130

    if cache is not None:
        try:
            cache.save()
        except OSError as exc:
            print(f"warning: could not write cache: {exc}", file=sys.stderr)

    print(json.dumps(stats.as_json(), indent=2))
    print(f"requests: {client.request_count}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
