"""What the dashboard card asks Home Assistant: the pictures of a TV, their thumbnails, and the FrameDeck gallery."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

import voluptuous as vol
from aiohttp import web
from homeassistant.components import websocket_api
from homeassistant.components.http import HomeAssistantView
from homeassistant.components.http.auth import async_sign_path
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from .art import gallery as gallery_mod
from .art import themes
from .const import DOMAIN, OPT_ORIENTATION, ROTATION_CHOICES
from .services import coordinator_for_entity, gallery_lang, get_gallery

THUMB_PATH = "/api/framedeck/thumbnail/{entry_id}/{content_id}"
SIGNED_FOR = timedelta(hours=6)


class ThumbnailView(HomeAssistantView):
    """A JPEG of one picture stored on a TV. Signed addresses only, or a logged-in user."""

    url = THUMB_PATH
    name = "api:framedeck:thumbnail"

    async def get(self, request: web.Request, entry_id: str, content_id: str) -> web.Response:
        hass: HomeAssistant = request.app["hass"]
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
            raise web.HTTPNotFound
        data = await entry.runtime_data.async_thumbnail(content_id)
        if data is None:
            raise web.HTTPNotFound
        return web.Response(body=data, content_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


def thumb_url(hass: HomeAssistant, entry_id: str, content_id: str) -> str:
    return async_sign_path(hass, THUMB_PATH.format(entry_id=entry_id, content_id=content_id), SIGNED_FOR)


#: the entities of a TV the card drives directly: {name for the card: (platform, key)}
CARD_ENTITIES = {"art_mode": ("switch", "art_mode"), "shuffle": ("switch", "shuffle"), "brightness": ("number", "brightness"),
                 "tone": ("number", "color_temperature"),
                 "rotation": ("select", "rotation"), "image": ("image", "artwork"), "refresh": ("button", "refresh")}


def entities_of(hass: HomeAssistant, unique_id: str) -> dict[str, str | None]:
    """The entity ids behind a TV, whatever the user renamed them to."""
    registry = er.async_get(hass)
    return {name: registry.async_get_entity_id(platform, DOMAIN, f"{unique_id}_{key}")
            for name, (platform, key) in CARD_ENTITIES.items()}


@websocket_api.websocket_command({vol.Required("type"): "framedeck/gallery", vol.Required("entity_id"): str})
@websocket_api.async_response
async def ws_gallery(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Everything the card needs to draw one TV."""
    try:
        c = coordinator_for_entity(hass, msg["entity_id"])
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "not_found", str(err))
        return
    state = c.data
    connection.send_result(msg["id"], {
        "entry_id": c.entry.entry_id,
        "name": c.entry.title,
        "entities": entities_of(hass, c.unique_id),
        "power_on": state.power_on,
        "art_mode": state.art_mode,
        "current": state.current,
        "brightness": state.brightness,
        "color_temperature": state.color_temperature,
        "orientation": c.entry.options.get(OPT_ORIENTATION, "landscape"),
        "rotation": {"minutes": state.rotation.minutes, "shuffle": state.rotation.shuffle, "known": state.rotation.known,
                     "choices": list(ROTATION_CHOICES)},
        "matte_types": state.matte_types,
        "matte_colors": state.matte_colors,
        "frames": themes.describe(),
        "target": list(c.target),
        "store_count": state.store_count,
        "artworks": [{**c.describe(a.content_id), "thumb": thumb_url(hass, c.entry.entry_id, a.content_id)}
                     for a in state.library],
    })


@websocket_api.websocket_command({
    vol.Required("type"): "framedeck/artgallery/browse",
    vol.Optional("query", default=""): str,
    vol.Optional("collection"): vol.Any(None, str),
    vol.Optional("portrait", default=False): bool,
    vol.Optional("page", default=0): vol.All(int, vol.Range(0, 200)),
    vol.Optional("lang"): vol.In(("en", "fr")),
})
@websocket_api.async_response
async def ws_gallery_browse(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """A page of the FrameDeck gallery; on the first page of a plain browse, the picture of the day too."""
    gallery = get_gallery(hass)
    try:
        cat = await gallery.catalog()
        found = await gallery.find(msg["query"], msg.get("collection"))
    except gallery_mod.GalleryError as err:
        connection.send_error(msg["id"], "gallery_failed", str(err))
        return
    lang = msg.get("lang") or gallery_lang(hass)   # the card's language, which can differ from the server's
    if msg["portrait"]:   # a TV hung vertically: its works first
        found = sorted(found, key=lambda w: 0 if w.orientation == "portrait" else 1)
    size, page = gallery_mod.PAGE, msg["page"]
    day = None
    if page == 0 and not msg["query"].strip() and not msg.get("collection"):
        d = gallery_mod.picture_of_the_day(cat.works, portrait=msg["portrait"])
        day = d.describe(cat.base_url, lang) if d else None
    connection.send_result(msg["id"], {
        "items": [w.describe(cat.base_url, lang) for w in found[page * size:(page + 1) * size]],
        "more": (page + 1) * size < len(found), "total": len(found), "count": len(cat.works), "day": day,
        "collections": [{"id": c.id, "name": c.title(lang), "count": c.count} for c in gallery_mod.featured(cat.collections, 1)]})


@callback
def async_setup_api(hass: HomeAssistant) -> None:
    hass.http.register_view(ThumbnailView())
    websocket_api.async_register_command(hass, ws_gallery)
    websocket_api.async_register_command(hass, ws_gallery_browse)
