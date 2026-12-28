---
name: run-listenbrainz-stats
description: Build, run, test and drive listenbrainz-stats - the ListenBrainz Home Assistant integration and its library/test CLI. Use when asked to run the test CLI, call collect_stats, start Home Assistant with the integration (offline or live), read its sensor states, take a screenshot of the dashboard / apexcharts cards, or run the unit and HA tests.
---

listenbrainz-stats is a Home Assistant custom integration
(`custom_components/listenbrainz_stats/`) on top of a small Python library
(`listenbrainz_stats/`) with a JSON test CLI. Agents drive it with
`.claude/skills/run-listenbrainz-stats/driver.py` (offline library calls; a
real HA instance in the background whose sensor states it reads from the
recorder DB) and `.claude/skills/run-listenbrainz-stats/screenshot.py`
(headless Chromium screenshot of a dashboard built from the README cards).

All paths are relative to the repo root (the directory with `pyproject.toml`).

## Prerequisites

Verified on Debian 12 (bookworm, arm64) with Python 3.11. Chromium for
screenshots needs these libraries (`playwright install-deps` fails on Debian,
it asks for Ubuntu font packages):

```bash
sudo apt-get install -y libglib2.0-0 libnspr4 libnss3 libatk1.0-0 libdbus-1-3 libx11-6 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxrandr2 libgbm1 libxcb1 libxkbcommon0 libasound2 libatspi2.0-0 fonts-dejavu-core
```

## Setup

```bash
bash .claude/skills/run-listenbrainz-stats/setup.sh
```

Creates `/tmp/listenbrainz-tools` (uv, Playwright + Chromium), `.venv`
(library, CLI, unit tests) and `.venv-ha` (Python 3.13 via uv, Home Assistant,
HA tests, the frontend and the packages HA's frontend needs under
`--skip-pip`). First run takes a few minutes; re-running is safe.

Live runs need only a user name (any public ListenBrainz user works); the
token is optional. Offline runs and the tests need nothing:

```bash
cp .env.example .env   # then set LISTENBRAINZ_USERNAME (and optionally LISTENBRAINZ_TOKEN)
```

**Requests are the scarce resource** (the project's top priority is few
ListenBrainz calls). Prefer `offline` and `ha-start --offline`; a live
`ha-start` on a fresh instance costs 3 requests, each later update 1.

## Run (agent path)

### Library internals - no network, no HA

Call `collect_stats` twice against one in-memory cache with a fake client
(`fake_listenbrainz.py`: the yearly counts of `docs/listenbrainz-alltime.png`,
`this_year` statistics that end 100 days before now):

```bash
.venv/bin/python .claude/skills/run-listenbrainz-stats/driver.py offline --now 2026-12-28T12:00:00+00:00
```

Expected: `run 1: 3 requests: listen-count, this_year, all_time`, `run 2: 1
requests: listen-count`, `listens_per_year=4275`, October to December `null`,
cached months 2026-01 … 2026-08.

### Test CLI - live

```bash
.venv/bin/listenbrainz-stats --no-cache        # JSON on stdout, "requests: 3" on stderr
.venv/bin/listenbrainz-stats                   # second cached run: "requests: 1"
```

### Home Assistant integration

```bash
.venv-ha/bin/python .claude/skills/run-listenbrainz-stats/driver.py ha-start --offline
.venv-ha/bin/python .claude/skills/run-listenbrainz-stats/driver.py ha-states
/tmp/listenbrainz-tools/bin/python .claude/skills/run-listenbrainz-stats/screenshot.py --dark
.venv-ha/bin/python .claude/skills/run-listenbrainz-stats/driver.py ha-stop
```

`ha-start` prints `READY` after the integration's first update (offline ~5 s,
live ~10 s because requests are 2 s apart). It runs `hass --skip-pip` in the
background with a config entry written directly to `.storage` (no UI flow),
the recorder, history, and a YAML dashboard `/listenbrainz-stats` whose cards
are **the ```yaml card examples from README.md** (user `rj` replaced by the
configured one). So a screenshot checks the documented YAML, and editing the
README changes the dashboard. `--offline` starts HA through `hass_offline.py`,
which patches `ListenBrainzClient` with the fake data (user `demo`).

| command | what it does |
|---|---|
| `driver.py ha-start [--offline] [--language de] [--interval 60]` | start HA on :8123, wait for the first update, exit 1 on failure |
| `driver.py ha-states` | latest state of every `sensor.listenbrainz_*` (with `months`/`years`), the store, and offline requests so far |
| `screenshot.py [--path /listenbrainz-stats/0] [--dark]` | onboards HA on first use (user `driver`), loads apexcharts-card v2.1.2 into `www/`, saves the screenshot; prints drawn bars per chart, HTTP errors, page errors |
| `driver.py ha-stop [--keep]` | stop HA; without `--keep` delete the config dir (it may hold the token) |

Expected offline screenshot: `Listens per month: 9 bars (12 paths)` (October
to December have no value and no visible bar) and `Listening Activity: 18 bars`,
totals 76,933 and 4,275 below it. Compare with `docs/listenbrainz-alltime.png`.

Artifacts: config dir `/tmp/listenbrainz-stats-ha/` (`run.log`,
`home-assistant_v2.db`, `.storage/listenbrainz_stats.01DRIVERENTRY`,
`dashboard.yaml`); screenshots `/tmp/listenbrainz-stats-shots/dashboard.png`,
or `failed.png` if no chart rendered.

Iterating on the integration or the README cards: `ha-stop --keep` then
`ha-start` (rewrites `configuration.yaml` and `dashboard.yaml`, keeps the
config entry, the store and the onboarded user), then `screenshot.py` again.
Switching between offline and live needs a plain `ha-stop` first (the entry's
user name differs).

## Run (human path)

`.venv/bin/listenbrainz-stats` prints the JSON. For HA, `ha-start` leaves a
normal instance at http://127.0.0.1:8123 (login `driver` / `driver-password`
once `screenshot.py` has onboarded it).

## Test

```bash
.venv/bin/pytest
.venv-ha/bin/pytest tests_ha
```

Both mock all HTTP; neither contacts ListenBrainz. The HA tests reuse the
payload builders from `tests/helpers.py`.

## Gotchas

- **apexcharts `graph_span` is fixed.** The all-time card needs the number of
  years by hand; bars sit on January 1st and `span.offset: -26w` centers them
  on their year label. With bars on July 1st the labels sit on year
  boundaries and an extra year label appears at the right.
- **A missing value still creates an SVG path.** apexcharts adds a
  zero-height `.apexcharts-bar-area` for `null`; `screenshot.py` counts only
  paths with a height, shown as `N bars (M paths)`.
- **The config flow's own requests are followed by the first update.** In HA
  tests, creating an entry also sets it up, so `listenbrainz.requests`
  contains the first update's requests after the flow's.
- **No frontend package → recovery mode.** `hass --skip-pip` without
  `home-assistant-frontend` updates once, logs `Activating recovery mode`, and
  restarts without custom integrations; `ha-states` then finds nothing.
  `setup.sh` installs the pinned frontend.
- **HA tests: `freezer.tick()` does not fire coordinator timers.** Use
  `async_fire_time_changed(hass, dt_util.utcnow() + delta)`.
- **Don't `pkill -f "hass -c ..."`** - the pattern matches the agent's own
  shell command line. The driver stops HA via `/tmp/listenbrainz-stats-ha/driver.pid`.
- **Moving the repo breaks the venvs**: re-run `setup.sh` after deleting
  `.venv`/`.venv-ha`.
- `page error: Transition was skipped. New ViewTransition started` in the
  screenshot output is harmless.
