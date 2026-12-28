# ListenBrainz Stats

A [Home Assistant](https://www.home-assistant.io/) integration that shows your
[ListenBrainz](https://listenbrainz.org/) listens: per month of the current
year and per year since your first listen, like the *Listening Activity* chart
on listenbrainz.org.

It is a port of [lastfm-stats](https://github.com/VolkerBohne/lastfm-stats)
and is built to send as few requests to ListenBrainz as possible: usually one
per update.

![The dashboard in Home Assistant, with demo data](docs/home-assistant-dashboard.png)

The all-time chart is modelled on *Listening Activity* on listenbrainz.org
([reference](docs/listenbrainz-alltime.png)).

## Home Assistant

### Install via HACS

1. In HACS open **⋮ → Custom repositories**, add
   `https://github.com/VolkerBohne/listenbrainz-stats` with type **Integration**.
2. Search for **ListenBrainz Stats**, download it and restart Home Assistant.

Home Assistant installs the `listenbrainz-stats` library itself from this
repository's release archive (see `requirements` in `manifest.json`).

**Manual install:** copy `custom_components/listenbrainz_stats` into the
`custom_components` folder of your Home Assistant configuration directory and
restart Home Assistant.

### Set up

**Settings → Devices & services → Add integration → ListenBrainz Stats**, then
enter your ListenBrainz user name. That is all ListenBrainz needs to read
public statistics.

The **token** is optional. Your user token from
<https://listenbrainz.org/settings/> only raises ListenBrainz's rate limits. It
is checked once when you enter it; with a token the user name is taken over in
the spelling ListenBrainz uses.

Under **Configure** you can change the update interval (default 180 minutes,
60 to 1440) and add, change or remove the token.

### Entities

Each configured user gets one device with these sensors (`<user>` is the
lowercase user name). Entity IDs are fixed and do not depend on the UI language.

| Entity | State |
|---|---|
| `sensor.listenbrainz_<user>_total_listens` | All-time listens, live from ListenBrainz |
| `sensor.listenbrainz_<user>_year_listens` | Listens in the current year (sum of the months that have a value). Attributes: `year`, `months` (`{"January": 500, …, "October": null}`), `stats_until`, `stats_updated` |
| `sensor.listenbrainz_<user>_month_01` … `_month_12` | Listens in that month of the current year |
| `sensor.listenbrainz_<user>_listens_per_year` | All-time listens divided by the years with listens, rounded up. Attributes: `years` (`{"2009": 52, …, "2026": 5211}`), `stats_until`, `stats_updated` |

**Missing values** are shown as *unknown* and as `null` in attributes, never as
0. That happens for months the ListenBrainz statistics do not cover yet,
for future months, and for everything if ListenBrainz has not calculated
statistics for the user yet. Charts leave such months and years empty.

The year switches automatically on January 1st (UTC).

### Dashboard

Both charts need [apexcharts-card](https://github.com/RomRider/apexcharts-card),
which you install from HACS (**Frontend**) first. Replace `rj` with your user
name.

**Listens per month** of the current year:

```yaml
type: custom:apexcharts-card
header:
  show: true
  title: Listens per month
  # With a data_generator the header would show the last bar, not the total.
  show_states: false
graph_span: 1y
span:
  start: year
yaxis:
  - min: 0
    apex_config:
      labels:
        formatter: |
          EVAL:(value) => Math.round(value)
series:
  - entity: sensor.listenbrainz_rj_year_listens
    name: Listens
    type: column
    color: "#eb743b"
    data_generator: |
      const year = entity.attributes.year;
      return Object.values(entity.attributes.months).map((count, index) => [
        new Date(year, index, 15).getTime(),
        count,
      ]);
```

**Listening Activity** for all years, with the totals below it as on
listenbrainz.org. `graph_span` fixes how many years are shown, ending with the
current one: set it to the number of years from your first listen to today
(2009 to 2026 makes `18y`), as Home Assistant cards cannot size it from the data.

```yaml
type: vertical-stack
cards:
  - type: custom:apexcharts-card
    header:
      show: true
      title: Listening Activity
      show_states: false
    graph_span: 18y
    span:
      end: year
      # Bars sit on January 1st; half a year of margin centers them on their label.
      offset: -26w
    yaxis:
      - min: 0
        apex_config:
          tickAmount: 9
          labels:
            formatter: |
              EVAL:(value) => value >= 1000 ? Math.round(value / 1000) + "k" : Math.round(value)
    apex_config:
      legend:
        show: false
      xaxis:
        labels:
          format: yyyy
    series:
      - entity: sensor.listenbrainz_rj_listens_per_year
        name: Listens
        type: column
        color: "#eb743b"
        data_generator: |
          return Object.entries(entity.attributes.years).map(([year, count]) => [
            new Date(Number(year), 0, 1).getTime(),
            count,
          ]);
  - type: horizontal-stack
    cards:
      - type: entity
        entity: sensor.listenbrainz_rj_total_listens
        name: Listens
      - type: entity
        entity: sensor.listenbrainz_rj_listens_per_year
        name: Listens per year
```

Without additional cards, an entities card lists the months; months without a
value show as *unknown* there:

```yaml
type: entities
title: Listens this year
entities:
  - sensor.listenbrainz_rj_year_listens
  - sensor.listenbrainz_rj_month_01
  - sensor.listenbrainz_rj_month_02
  - sensor.listenbrainz_rj_month_03
  - sensor.listenbrainz_rj_month_04
  - sensor.listenbrainz_rj_month_05
  - sensor.listenbrainz_rj_month_06
  - sensor.listenbrainz_rj_month_07
  - sensor.listenbrainz_rj_month_08
  - sensor.listenbrainz_rj_month_09
  - sensor.listenbrainz_rj_month_10
  - sensor.listenbrainz_rj_month_11
  - sensor.listenbrainz_rj_month_12
```

## How it works

Everything comes from three ListenBrainz endpoints; the integration never
pages through individual listens.

| Data | Endpoint |
|---|---|
| All-time listens (live) | `GET /1/user/<user>/listen-count` |
| Months of this and last year | `GET /1/stats/user/<user>/listening-activity?range=this_year` |
| Listens per year | `GET /1/stats/user/<user>/listening-activity?range=all_time` |

The statistics responses are stored and reused: `this_year` for 12 hours,
`all_time` for 24 hours. ListenBrainz recalculates statistics at most once a
day, so this delays new numbers by a few hours at most.

| Situation | Requests |
|---|---|
| Update while stored statistics are fresh | 1 |
| Update after 12 hours | 2 |
| Update after 24 hours | 3 |
| Per day at the default interval of 180 minutes | about 11 |
| Restart with a fresh store | 1 |
| Setup | 1, plus 1 to check a token |

Requests are at least 2 seconds apart (ListenBrainz asks for at most one per
second). On HTTP 429 the integration waits as long as ListenBrainz says in
`X-RateLimit-Reset-In`, and network or server errors are retried with backoff.

### Data freshness

The monthly and yearly numbers are the ListenBrainz **statistics**, which the
server calculates in batches. `stats_until` says up to which moment they count
listens, `stats_updated` when they were calculated. Months after `stats_until`
have no value and stay empty until ListenBrainz updates its statistics. This
is intended: the integration does not count listens itself, to keep requests
low. Only the all-time total is live.

In December 2026, for example, `this_year` ended on 16 September for every
user, while `all_time` was up to date.

### Cache

Months whose statistics are final are kept in Home Assistant's storage
(`<config>/.storage/listenbrainz_stats.<entry_id>`) together with the stored
statistics responses. A month counts as final once `stats_until` lies 14 days
past its end. The file is part of Home Assistant backups and is deleted when
the integration is removed.

ListenBrainz accepts listens with old timestamps at any time, for example
from an import. If you imported or deleted listens in an already cached
month, remove and re-add the integration.

## Troubleshooting

- **User not found** during setup: check the user name on
  `https://listenbrainz.org/user/<user>/`.
- **Invalid token** / **token belongs to another user**: copy the token again
  from <https://listenbrainz.org/settings/>, or leave the field empty.
- **Everything except the total is unknown**: ListenBrainz has not calculated
  statistics for the user yet (it answers with HTTP 204). This resolves itself
  once it has.
- **The last months are unknown**: see [Data freshness](#data-freshness).

## Development

The library (`listenbrainz_stats/`) and its tests run on Python 3.10+; the
Home Assistant tests need Python 3.13 or newer and a separate virtualenv:

```bash
python -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest

python3.13 -m venv .venv-ha
.venv-ha/bin/pip install -e '.[ha-test]'
.venv-ha/bin/pytest tests_ha
```

Tests mock all HTTP; they never contact ListenBrainz.

The **test CLI** prints exactly the data the sensors get, as JSON, and the
number of requests on stderr. It reads `LISTENBRAINZ_USERNAME` and the optional
`LISTENBRAINZ_TOKEN` from the environment or `.env` (see `.env.example`) and
caches like Home Assistant in `~/.cache/listenbrainz-stats/`:

```bash
.venv/bin/listenbrainz-stats            # cached: usually 1 request
.venv/bin/listenbrainz-stats --refresh  # ignore the cache
.venv/bin/listenbrainz-stats --no-cache --user some_user
```

`.claude/skills/run-listenbrainz-stats/` starts a real Home Assistant with the
integration, offline or live, and screenshots the dashboard built from the
cards in this README.

## Releasing

Home Assistant installs the library from the release archive named in
`custom_components/listenbrainz_stats/manifest.json`, so a release must keep
these in sync:

1. Bump `version` in `pyproject.toml`, `listenbrainz_stats/__init__.py` and
   `manifest.json`.
2. Point the URL in `manifest.json` → `requirements` at the new tag
   (`.../archive/refs/tags/vX.Y.Z.zip`).
3. After merging, publish a GitHub release with the tag `vX.Y.Z`. HACS offers
   that release, and without the tag the requirement cannot be installed.
