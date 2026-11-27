"""Constants for FrameDeck."""
from __future__ import annotations

from typing import Final

DOMAIN: Final = "framedeck"
VERSION: Final = "0.1.0"
MANUFACTURER: Final = "Samsung"
CLIENT_NAME: Final = "FrameDeck HA"

CONF_TOKEN: Final = "token"
CONF_MAC: Final = "mac"
CONF_MODEL: Final = "model"
CONF_USE_TLS: Final = "use_tls"   # only ever set by the tests: a real TV is plain on 8001 and TLS on 8002

DEFAULT_PORT: Final = 8002

# Options
OPT_SCAN_INTERVAL: Final = "scan_interval"
OPT_DEFAULT_FIT: Final = "default_fit"
OPT_DEFAULT_MATTE: Final = "default_matte"
OPT_MIN_QUALITY: Final = "min_quality"
OPT_KEEP_SENT: Final = "keep_sent"
OPT_WALL_GAP: Final = "wall_gap"
OPT_MUSEUMS: Final = "museums"
OPT_MUSEUM_KIND: Final = "museum_kind"
OPT_ORIENTATION: Final = "orientation"

DEFAULT_SCAN_INTERVAL: Final = 30      # seconds
MIN_SCAN_INTERVAL: Final = 10
DEFAULT_FIT: Final = "auto"
DEFAULT_MATTE: Final = "none"
DEFAULT_KEEP_SENT: Final = 0           # 0 = never delete what Home Assistant sent
DEFAULT_WALL_GAP: Final = 0.03
DEFAULT_ORIENTATION: Final = "landscape"

EVENT_ARTWORK_CHANGED: Final = "framedeck_artwork_changed"
EVENT_PICTURE_SENT: Final = "framedeck_picture_sent"

#: minutes; 0 = off. The values the TV's own menu offers.
ROTATION_CHOICES: Final = (0, 3, 15, 60, 720, 1440, 10080)

#: full library every N polls (the cheap poll only asks "Art Mode? which picture?")
LIBRARY_EVERY: Final = 10
SETTINGS_EVERY: Final = 4

THUMB_CACHE: Final = 400               # pictures kept in memory per TV
STORE_VERSION: Final = 1

CARD_URL: Final = "/framedeck_static/framedeck-card.js"

SLOT_DAILY: Final = "artwork_of_the_day"

ATTR_CONTENT_ID: Final = "content_id"
