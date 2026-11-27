"""Diagnostics: what helps to understand a problem, without anything that identifies the home."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.core import HomeAssistant

from .const import CONF_MAC, CONF_TOKEN, VERSION
from .coordinator import FrameDeckConfigEntry

REDACT = {CONF_TOKEN, CONF_MAC, CONF_HOST, CONF_NAME, "host", "mac", "device_id", "name", "title", "subtitle", "source",
          "unique_id"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: FrameDeckConfigEntry) -> dict[str, Any]:
    c = entry.runtime_data
    state = c.data
    return {
        "version": VERSION,
        "entry": {"data": async_redact_data(dict(entry.data), REDACT), "options": dict(entry.options)},
        "tv": async_redact_data(asdict(state.info), REDACT) if state.info else None,
        "state": {
            "power_on": state.power_on, "art_mode": state.art_mode, "api_version": state.api_version,
            "artworks": len(state.library), "art_store": state.store_count, "brightness": state.brightness,
            "rotation": asdict(state.rotation), "matte_types": state.matte_types, "matte_colors": state.matte_colors,
            "settings": sorted(state.settings), "target": list(c.target),
            "mattes_in_use": sorted({a.matte_id for a in state.library if a.matte_id}),
        },
        "remembered": {"pictures": len(c.meta["items"]), "slots": sorted(c.meta["slots"])},
        "last_report": c.last_report,
        "last_update_success": c.last_update_success,
    }
