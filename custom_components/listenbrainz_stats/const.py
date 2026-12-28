"""Constants for the ListenBrainz Stats integration."""

from __future__ import annotations

import logging

DOMAIN = "listenbrainz_stats"
LOGGER = logging.getLogger(__package__)

CONF_TOKEN = "token"

# Minutes between updates. An update costs one request (listen-count) while the
# stored statistics are fresh; ListenBrainz recalculates statistics at most
# daily, so polling more often would only refresh the all-time total.
DEFAULT_SCAN_INTERVAL = 180
MIN_SCAN_INTERVAL = 60
MAX_SCAN_INTERVAL = 1440

STORAGE_VERSION = 1

# Status ListenBrainz answers for an unknown user.
STATUS_USER_NOT_FOUND = 404
