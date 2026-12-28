"""Run `hass` with ListenBrainz replaced by fake_listenbrainz (no network).

Started by `driver.py ha-start --offline`; arguments go to hass unchanged.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fake_listenbrainz  # noqa: E402

fake_listenbrainz.install()

from homeassistant.__main__ import main  # noqa: E402

sys.exit(main())
