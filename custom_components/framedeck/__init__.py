"""FrameDeck: the art on Samsung The Frame TVs, from Home Assistant.

Talks to the TVs directly on the local network. No cloud, no account, no other app needed.
"""
from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .api import async_setup_api
from .const import CARD_URL, DOMAIN, VERSION
from .coordinator import FrameCoordinator, FrameDeckConfigEntry
from .services import async_setup_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.MEDIA_PLAYER, Platform.IMAGE, Platform.SWITCH, Platform.NUMBER, Platform.SELECT, Platform.BUTTON,
    Platform.SENSOR,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Once per Home Assistant: the actions, the dashboard card, and what the card asks."""
    hass.data.setdefault(DOMAIN, {})
    async_setup_services(hass)
    async_setup_api(hass)
    card = Path(__file__).parent / "www" / "framedeck-card.js"
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(card), cache_headers=False)])
    if "frontend" in hass.config.components:
        from homeassistant.components.frontend import add_extra_js_url  # noqa: PLC0415

        add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
    else:  # a Home Assistant without its interface: there is no dashboard to put the card on
        _LOGGER.debug("frontend not loaded: the dashboard card is not registered")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: FrameDeckConfigEntry) -> bool:
    coordinator = FrameCoordinator(hass, entry)
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FrameDeckConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: FrameDeckConfigEntry) -> None:
    """Forget what was remembered about this TV's pictures. The pictures themselves stay on the TV."""
    from homeassistant.helpers.storage import Store  # noqa: PLC0415

    from .const import STORE_VERSION  # noqa: PLC0415

    await Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()
