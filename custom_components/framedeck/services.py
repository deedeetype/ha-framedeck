"""The actions automations call: send, check, collage, wall, the FrameDeck gallery, and the housekeeping of the TV's library."""
from __future__ import annotations

import asyncio
import hashlib
import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import sources
from .art import imaging, pipeline, studio, themes
from .art import gallery as gallery_mod
from .art.pipeline import Recipe
from .const import (
    DEFAULT_FIT,
    DEFAULT_MATTE,
    DEFAULT_WALL_GAP,
    DOMAIN,
    OPT_DEFAULT_FIT,
    OPT_DEFAULT_MATTE,
    OPT_MIN_QUALITY,
    OPT_ORIENTATION,
    OPT_WALL_GAP,
    SLOT_DAILY,
    VERSION,
)
from .coordinator import FrameCoordinator, problem

_LOGGER = logging.getLogger(__name__)

SERVICE_SEND_PICTURE = "send_picture"
SERVICE_CHECK_PICTURE = "check_picture"
SERVICE_SEND_COLLAGE = "send_collage"
SERVICE_SEND_WALL = "send_wall"
SERVICE_SEND_GALLERY = "send_gallery_artwork"
SERVICE_SEARCH_GALLERY = "search_gallery"
# 0.1 names, kept so existing automations keep working: they now use the gallery (the museums are gone)
SERVICE_SEND_MUSEUM = "send_museum_artwork"
SERVICE_SEARCH_MUSEUMS = "search_museums"
SERVICE_SHOW = "show_artwork"
SERVICE_SHOW_RANDOM = "show_random"
SERVICE_DELETE = "delete_artworks"
SERVICE_FAVORITE = "set_favorite"
SERVICE_MATTE = "set_matte"
SERVICE_ROTATION = "set_rotation"
SERVICE_LIST = "list_artworks"

FOCUS = ("smart", "center", "top", "bottom", "left", "right")
POSITIONS = ("bottom_left", "bottom_right", "top_left", "top_right")
QUALITIES = ("none", *imaging.QUALITY_ORDER)

TARGET = {  # the usual target fields, all optional
    vol.Optional("entity_id"): cv.comp_entity_ids,
    vol.Optional("device_id"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("area_id"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("floor_id"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("label_id"): vol.All(cv.ensure_list, [cv.string]),
}

TARGET_KEYS = tuple(str(k) for k in TARGET)

EFFECT_FIELDS = {
    vol.Optional("effect"): vol.In(studio.EFFECTS),
    vol.Optional("effect_strength"): vol.All(vol.Coerce(float), vol.Range(0, 1)),
    vol.Optional("grain"): vol.All(vol.Coerce(float), vol.Range(0, 1)),
}

PICTURE_FIELDS = {
    vol.Optional("fit"): vol.In(imaging.FITS),
    vol.Optional("focus"): vol.In(FOCUS),
    vol.Optional("background"): cv.string,
    vol.Optional("matte"): cv.string,
    vol.Optional("frame"): vol.In(("none", *themes.THEMES)),
    **EFFECT_FIELDS,
    vol.Optional("title"): cv.string,
    vol.Optional("subtitle"): cv.string,
    vol.Optional("caption"): cv.boolean,
    vol.Optional("caption_position"): vol.In(POSITIONS),
    vol.Optional("show", default=True): cv.boolean,
    vol.Optional("slot"): cv.string,
    vol.Optional("min_quality"): vol.In(QUALITIES),
    vol.Optional("reuse", default=True): cv.boolean,
}

SEND_PICTURE_SCHEMA = vol.Schema({**TARGET, vol.Required("source"): cv.string,
                                  vol.Optional("pick", default="random"): vol.In(sources.PICKS), **PICTURE_FIELDS})
CHECK_PICTURE_SCHEMA = vol.Schema({**TARGET, vol.Required("source"): cv.string,
                                   vol.Optional("pick", default="random"): vol.In(sources.PICKS),
                                   vol.Optional("matte"): cv.string})
SEND_COLLAGE_SCHEMA = vol.Schema({
    **TARGET, vol.Required("sources"): vol.All(cv.ensure_list, [cv.string], vol.Length(min=1)),
    vol.Optional("count"): vol.All(vol.Coerce(int), vol.Range(1, 6)),
    vol.Optional("pick", default="random"): vol.In(sources.PICKS),
    vol.Optional("layout", default="auto"): vol.In(("auto", *studio.LAYOUTS)),
    vol.Optional("background", default="night"): cv.string,
    vol.Optional("gutter", default=0.02): vol.All(vol.Coerce(float), vol.Range(0, 0.05)),
    **EFFECT_FIELDS, vol.Optional("title"): cv.string,
    vol.Optional("show", default=True): cv.boolean, vol.Optional("slot"): cv.string,
})
SEND_WALL_SCHEMA = vol.Schema({
    vol.Required("screens"): vol.All(cv.ensure_list, [cv.entity_id], vol.Length(min=2)),
    vol.Required("source"): cv.string, vol.Optional("pick", default="random"): vol.In(sources.PICKS),
    vol.Optional("gap"): vol.All(vol.Coerce(float), vol.Range(0, 0.5)),
    vol.Optional("focus", default="smart"): vol.In(FOCUS), **EFFECT_FIELDS,
    vol.Optional("title"): cv.string, vol.Optional("show", default=True): cv.boolean,
    vol.Optional("slot"): cv.string,
})
GALLERY_FIELDS = {
    vol.Optional("query", default=""): cv.string,
    vol.Optional("collection"): cv.string,
}
SEND_GALLERY_SCHEMA = vol.Schema({
    **TARGET, **GALLERY_FIELDS, vol.Optional("artwork"): cv.string,
    vol.Optional("pick", default="random"): vol.In(("random", "daily")),
    vol.Optional("same_on_all", default=True): cv.boolean,
    **{k: v for k, v in PICTURE_FIELDS.items() if str(k) not in ("title", "subtitle")},
})
SEARCH_GALLERY_SCHEMA = vol.Schema({**GALLERY_FIELDS, vol.Optional("page", default=0): vol.All(vol.Coerce(int), vol.Range(0, 200))})
# the old names take the same fields; what a 0.1 automation still passes (museums, kind) is let through and ignored
SEND_MUSEUM_SCHEMA = SEND_GALLERY_SCHEMA.extend({}, extra=vol.ALLOW_EXTRA)
SEARCH_MUSEUMS_SCHEMA = SEARCH_GALLERY_SCHEMA.extend({}, extra=vol.ALLOW_EXTRA)
SHOW_SCHEMA = vol.Schema({**TARGET, vol.Required("content_id"): cv.string})
SHOW_RANDOM_SCHEMA = vol.Schema({**TARGET, vol.Optional("favorites_only", default=False): cv.boolean})
DELETE_SCHEMA = vol.Schema({
    **TARGET, vol.Optional("content_ids"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("sent_by_home_assistant", default=False): cv.boolean,
    vol.Optional("keep_favorites", default=True): cv.boolean,
})
FAVORITE_SCHEMA = vol.Schema({**TARGET, vol.Optional("content_id"): cv.string,
                              vol.Optional("favorite", default=True): cv.boolean})
MATTE_SCHEMA = vol.Schema({**TARGET, vol.Optional("content_id"): cv.string, vol.Required("matte"): cv.string})
ROTATION_SCHEMA = vol.Schema({**TARGET, vol.Optional("minutes"): vol.All(vol.Coerce(int), vol.Range(0, 10080)),
                              vol.Optional("shuffle"): cv.boolean})
LIST_SCHEMA = vol.Schema({**TARGET})


# --------------------------------------------------------------------------------------------- helpers
@callback
def get_gallery(hass: HomeAssistant) -> gallery_mod.Gallery:
    data = hass.data.setdefault(DOMAIN, {})
    if "gallery" not in data:
        data["gallery"] = gallery_mod.Gallery(async_get_clientsession(hass), version=VERSION)
    return data["gallery"]


def gallery_lang(hass: HomeAssistant) -> str:
    return "fr" if (hass.config.language or "").lower().startswith("fr") else "en"


@callback
def loaded_coordinators(hass: HomeAssistant) -> list[FrameCoordinator]:
    return [e.runtime_data for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]


@callback
def coordinator_for_entity(hass: HomeAssistant, entity_id: str) -> FrameCoordinator:
    entry = er.async_get(hass).async_get(entity_id)
    config_entry = hass.config_entries.async_get_entry(entry.config_entry_id) if entry and entry.config_entry_id else None
    if config_entry is None or config_entry.domain != DOMAIN:
        raise problem("not_a_frame", entity=entity_id)
    if config_entry.state is not ConfigEntryState.LOADED:
        raise problem("not_ready", name=config_entry.title)
    return config_entry.runtime_data


def _as_set(value: Any) -> set[str]:
    if not value or value == "none":
        return set()
    return {value} if isinstance(value, str) else {str(v) for v in value}


def targeted_entry_ids(hass: HomeAssistant, data: dict[str, Any]) -> set[str]:
    """The TVs a target designates: by one of their entities, their device, their area, floor or label.

    Written against the registries rather than Home Assistant's own helper, whose signature changed between
    releases; this reads the same on every version the integration supports.
    """
    entities, devices = _as_set(data.get("entity_id")), _as_set(data.get("device_id"))
    areas, labels = _as_set(data.get("area_id")), _as_set(data.get("label_id"))
    floors = _as_set(data.get("floor_id"))
    area_registry = ar.async_get(hass)
    if floors:
        areas |= {a.id for a in area_registry.async_list_areas() if a.floor_id in floors}
    if labels:
        areas |= {a.id for a in area_registry.async_list_areas() if labels & set(a.labels)}
    everything = "all" in entities
    entity_registry, device_registry = er.async_get(hass), dr.async_get(hass)
    found: set[str] = set()
    for entry in hass.config_entries.async_entries(DOMAIN):
        mine = er.async_entries_for_config_entry(entity_registry, entry.entry_id)
        tvs = dr.async_entries_for_config_entry(device_registry, entry.entry_id)
        device_areas = {d.id: d.area_id for d in tvs}
        if (
            everything
            or any(e.entity_id in entities or labels & set(e.labels) for e in mine)
            or any(d.id in devices or labels & set(d.labels) or (d.area_id and d.area_id in areas) for d in tvs)
            # an entity can be placed in another area than its device
            or any((e.area_id or device_areas.get(e.device_id or "")) in areas for e in mine if areas)
        ):
            found.add(entry.entry_id)
    return found


async def _targets(call: ServiceCall) -> list[FrameCoordinator]:
    """The TVs a call is aimed at. With a single TV configured, the target may be left out."""
    hass = call.hass
    has_target = any(call.data.get(k) for k in ("entity_id", "device_id", "area_id", "floor_id", "label_id"))
    if not has_target:
        every = loaded_coordinators(hass)
        if len(every) == 1:
            return every
        raise problem("no_target")
    ids = targeted_entry_ids(hass, call.data)
    found = [e.runtime_data for e in hass.config_entries.async_entries(DOMAIN)
             if e.entry_id in ids and e.state is ConfigEntryState.LOADED]
    if not found:
        raise problem("no_target")
    return found


async def _each(coordinators: list[FrameCoordinator], work) -> list[dict[str, Any]]:
    """Run ``work(coordinator)`` on every TV at once. One TV: its error is raised. Several: each result says how
    it went, and the call fails only when every TV failed."""
    if len(coordinators) == 1:
        c = coordinators[0]
        return [{"name": c.entry.title, "entry_id": c.entry.entry_id, **(await work(c) or {})}]
    done = await asyncio.gather(*(work(c) for c in coordinators), return_exceptions=True)
    out: list[dict[str, Any]] = []
    first: BaseException | None = None
    for c, res in zip(coordinators, done, strict=True):
        base = {"name": c.entry.title, "entry_id": c.entry.entry_id}
        if isinstance(res, HomeAssistantError):
            first = first or res
            out.append({**base, "error": str(res)})
        elif isinstance(res, BaseException):
            raise res
        else:
            out.append({**base, **(res or {})})
    if first is not None and all("error" in o for o in out):
        raise first
    return out


def _effect(data: dict[str, Any]) -> dict[str, Any]:
    effect: dict[str, Any] = {}
    if data.get("effect") and data["effect"] != "original":
        effect["effect"] = data["effect"]
        if "effect_strength" in data:
            effect["strength"] = data["effect_strength"]
    if data.get("grain"):
        effect["grain"] = data["grain"]
    return effect


def _recipe(c: FrameCoordinator, data: dict[str, Any], *, title: str = "", subtitle: str = "") -> Recipe:
    """What the call says, completed by this TV's own defaults."""
    o = c.entry.options
    frame = data.get("frame")
    return Recipe(
        fit=data.get("fit") or o.get(OPT_DEFAULT_FIT, DEFAULT_FIT),
        focus=data.get("focus", "smart"),
        background=data.get("background", "#000000"),
        matte=data.get("matte") or o.get(OPT_DEFAULT_MATTE, DEFAULT_MATTE),
        theme=None if frame in (None, "none") else frame,
        effect=_effect(data),
        title=data.get("title") or title,
        subtitle=data.get("subtitle") or subtitle,
        caption=bool(data.get("caption", False)),
        caption_position=data.get("caption_position", "bottom_left"),
    )


def _min_quality(c: FrameCoordinator, data: dict[str, Any]) -> str | None:
    value = data.get("min_quality") or c.entry.options.get(OPT_MIN_QUALITY)
    return None if value in (None, "", "none") else value


def _entity_hint(call: ServiceCall) -> str | None:
    ids = call.data.get("entity_id")
    return ids[0] if isinstance(ids, list) and ids else None


# --------------------------------------------------------------------------------------------- handlers
async def _send_picture(call: ServiceCall) -> ServiceResponse:
    coordinators = await _targets(call)
    picture = (await sources.async_read(call.hass, call.data["source"], pick=call.data["pick"],
                                        entity_id=_entity_hint(call)))[0]

    async def work(c: FrameCoordinator) -> dict[str, Any]:
        return await c.async_send(picture.data, _recipe(c, call.data, title=picture.label), show=call.data["show"],
                                  slot=call.data.get("slot"), min_quality=_min_quality(c, call.data),
                                  source=picture.origin, reuse=call.data["reuse"])

    return {"source": picture.origin, "results": await _each(coordinators, work)}


async def _check_picture(call: ServiceCall) -> ServiceResponse:
    coordinators = await _targets(call)
    picture = (await sources.async_read(call.hass, call.data["source"], pick=call.data["pick"],
                                        entity_id=_entity_hint(call)))[0]

    async def work(c: FrameCoordinator) -> dict[str, Any]:
        matte = c.check_matte(call.data.get("matte") or c.entry.options.get(OPT_DEFAULT_MATTE, DEFAULT_MATTE))
        report = await c.async_check(picture.data, matte)
        minimum = _min_quality(c, call.data)
        return {**report.as_dict(), "matte": matte, "meets_minimum": report.meets(minimum), "minimum": minimum}

    return {"source": picture.origin, "results": await _each(coordinators, work)}


async def _send_collage(call: ServiceCall) -> ServiceResponse:
    coordinators = await _targets(call)
    data = call.data
    layout = data["layout"]
    wanted = data.get("count") or (studio.CAPACITY[layout] if layout in studio.CAPACITY else 6)
    pictures = await sources.async_read_many(call.hass, data["sources"], pick=data["pick"], count=wanted,
                                             entity_id=_entity_hint(call))
    title = data.get("title") or "Collage"

    async def work(c: FrameCoordinator) -> dict[str, Any]:
        try:
            prepared = await call.hass.async_add_executor_job(
                lambda: pipeline.build_collage([p.data for p in pictures], c.target, layout=layout,
                                               background=data["background"], gutter=data["gutter"], effect=_effect(data)))
        except imaging.ImageError as err:
            raise problem("unreadable_picture", detail=str(err)) from err
        return await c.async_send_prepared(prepared, title=title, source="collage", show=data["show"], slot=data.get("slot"))

    return {"pictures": [p.origin for p in pictures], "results": await _each(coordinators, work)}


async def _send_wall(call: ServiceCall) -> ServiceResponse:
    hass, data = call.hass, call.data
    screens = [coordinator_for_entity(hass, e) for e in data["screens"]]
    if len({c.entry.entry_id for c in screens}) != len(screens):
        raise problem("wall_same_tv")
    picture = (await sources.async_read(hass, data["source"], pick=data["pick"], entity_id=data["screens"][0]))[0]
    gap = data["gap"] if "gap" in data else float(screens[0].entry.options.get(OPT_WALL_GAP, DEFAULT_WALL_GAP))
    try:
        panels = await hass.async_add_executor_job(
            lambda: pipeline.build_wall(picture.data, [c.target for c in screens], gap=gap, focus=data["focus"],
                                        effect=_effect(data)))
    except imaging.ImageError as err:
        raise problem("unreadable_picture", detail=str(err)) from err
    title = data.get("title") or picture.label
    slot = data.get("slot")
    total = len(screens)

    # every panel is sent first, then all are shown together: the wall changes in one go
    async def send(i: int) -> dict[str, Any]:
        return await screens[i].async_send_prepared(panels[i], title=f"{title} ({i + 1}/{total})", source=picture.origin,
                                                    show=False, slot=slot)

    sent = await asyncio.gather(*(send(i) for i in range(total)))
    if data["show"]:
        shown = await asyncio.gather(*(c.async_show(r["content_id"]) for c, r in zip(screens, sent, strict=True)))
        for r, ok in zip(sent, shown, strict=True):
            r["shown"] = ok
    return {"source": picture.origin, "gap": gap,
            "results": [{"name": c.entry.title, "entry_id": c.entry.entry_id, "panel": i + 1, **r}
                        for i, (c, r) in enumerate(zip(screens, sent, strict=True))]}


async def _send_gallery(call: ServiceCall) -> ServiceResponse:
    coordinators = await _targets(call)
    hass, data = call.hass, call.data
    gallery = get_gallery(hass)
    daily = data["pick"] == "daily"
    downloads: dict[str, bytes] = {}
    lock = asyncio.Lock()

    async def artwork_for(c: FrameCoordinator) -> gallery_mod.Work:
        if data.get("artwork"):
            return await gallery.get(data["artwork"])
        # one call: the same work on every TV, unless same_on_all is off (then each TV draws its own)
        who = "" if data["same_on_all"] else c.unique_id
        art = await gallery.pick(data["query"], collection=data.get("collection"), daily=daily,
                                 seed=_seed(call.context.id, data["query"], who),
                                 orientation=c.entry.options.get(OPT_ORIENTATION, "landscape"))
        if art is None:
            raise problem("gallery_nothing", query=data["query"] or data.get("collection") or "*")
        return art

    async def work(c: FrameCoordinator) -> dict[str, Any]:
        try:
            art = await artwork_for(c)
            async with lock:                       # several TVs showing the same work download it once
                if art.key not in downloads:
                    downloads[art.key] = await gallery.download(art)
        except gallery_mod.GalleryError as err:
            raise problem("gallery_failed", detail=str(err)) from err
        recipe = _recipe(c, data, title=art.title or art.label, subtitle=art.credit)
        slot = data.get("slot") or (SLOT_DAILY if daily else None)
        result = await c.async_send(downloads[art.key], recipe, show=data["show"], slot=slot,
                                    min_quality=_min_quality(c, data), source=art.key, reuse=data["reuse"])
        return {**result, "artwork": art.describe(gallery.base, gallery_lang(hass))}

    return {"results": await _each(coordinators, work)}


def _seed(*parts: Any) -> int:
    return int.from_bytes(hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()[:8], "big")


async def _search_gallery(call: ServiceCall) -> ServiceResponse:
    gallery = get_gallery(call.hass)
    try:
        found = await gallery.find(call.data["query"], call.data.get("collection"))
        cat = await gallery.catalog()
    except gallery_mod.GalleryError as err:
        raise problem("gallery_failed", detail=str(err)) from err
    page, size = call.data["page"], gallery_mod.PAGE
    lang = gallery_lang(call.hass)
    return {"items": [w.describe(cat.base_url, lang) for w in found[page * size:(page + 1) * size]],
            "total": len(found), "more": (page + 1) * size < len(found),
            "collections": [{"id": c.id, "name": c.title(lang), "count": c.count} for c in gallery_mod.featured(cat.collections, 1)]}


async def _old_name(call: ServiceCall) -> ServiceResponse:
    if not call.hass.data.setdefault(DOMAIN, {}).get("warned_museums"):
        call.hass.data[DOMAIN]["warned_museums"] = True
        _LOGGER.warning("framedeck.%s is now framedeck.%s: the museums were replaced by the FrameDeck gallery. "
                        "Please update your automations; the old name still works for now.", call.service,
                        SERVICE_SEND_GALLERY if call.service == SERVICE_SEND_MUSEUM else SERVICE_SEARCH_GALLERY)
    data = {k: v for k, v in call.data.items() if k not in ("museums", "kind")}
    schema = SEND_GALLERY_SCHEMA if call.service == SERVICE_SEND_MUSEUM else SEARCH_GALLERY_SCHEMA
    unknown = set(data) - {str(k) for k in schema.schema} - set(TARGET_KEYS)
    if unknown:
        raise vol.Invalid(f"extra keys not allowed: {', '.join(sorted(unknown))}")
    if str(data.get("artwork", "")).split(":")[0] in ("met", "cleveland", "rijks"):
        raise problem("gallery_failed", detail=f"{data['artwork']} was a museum work; the gallery uses its own keys "
                                                 "(see framedeck.search_gallery)")
    new = ServiceCall(call.hass, call.domain, call.service, data, call.context, call.return_response)
    return await (_send_gallery(new) if call.service == SERVICE_SEND_MUSEUM else _search_gallery(new))


async def _show(call: ServiceCall) -> ServiceResponse:
    async def work(c: FrameCoordinator) -> dict[str, Any]:
        return {"shown": await c.async_show(call.data["content_id"])}
    return {"results": await _each(await _targets(call), work)}


async def _show_random(call: ServiceCall) -> ServiceResponse:
    async def work(c: FrameCoordinator) -> dict[str, Any]:
        shown = await c.async_random(favorites_only=call.data["favorites_only"])
        return {"shown": shown, "content_id": c.data.current}
    return {"results": await _each(await _targets(call), work)}


async def _delete(call: ServiceCall) -> ServiceResponse:
    data = call.data
    if not data.get("content_ids") and not data["sent_by_home_assistant"]:
        raise problem("delete_nothing")

    async def work(c: FrameCoordinator) -> dict[str, Any]:
        on_tv = {a.content_id: a for a in c.data.library} if c.data else {}
        ids = [i for i in data.get("content_ids", []) if i in on_tv]
        if data["sent_by_home_assistant"]:
            ids += [cid for cid in c.meta["items"] if cid in on_tv and cid not in ids]
        skipped = [i for i in ids if data["keep_favorites"] and on_tv[i].favorite]
        deleted, kept = await c.async_delete([i for i in ids if i not in skipped])
        return {"deleted": deleted, "refused_by_tv": kept, "kept_favorites": skipped}

    return {"results": await _each(await _targets(call), work)}


def _current_or(c: FrameCoordinator, content_id: str | None) -> str:
    cid = content_id or (c.data.current if c.data else None)
    if not cid:
        raise problem("nothing_on_screen", name=c.entry.title)
    return cid


async def _favorite(call: ServiceCall) -> ServiceResponse:
    async def work(c: FrameCoordinator) -> dict[str, Any]:
        cid = _current_or(c, call.data.get("content_id"))
        await c.async_set_favorite(cid, call.data["favorite"])
        return {"content_id": cid, "favorite": call.data["favorite"]}
    return {"results": await _each(await _targets(call), work)}


async def _matte(call: ServiceCall) -> ServiceResponse:
    async def work(c: FrameCoordinator) -> dict[str, Any]:
        cid = _current_or(c, call.data.get("content_id"))
        changed, refused = await c.async_change_matte([cid], call.data["matte"])
        if refused and not changed:
            raise problem("matte_refused", detail=refused.get(cid, ""))
        return {"content_id": cid, "matte": call.data["matte"], "changed": bool(changed)}
    return {"results": await _each(await _targets(call), work)}


async def _rotation(call: ServiceCall) -> ServiceResponse:
    async def work(c: FrameCoordinator) -> dict[str, Any]:
        confirmed = await c.async_set_rotation(call.data.get("minutes"), call.data.get("shuffle"))
        r = c.data.rotation
        return {"minutes": r.minutes, "shuffle": r.shuffle, "confirmed_by_tv": confirmed}
    return {"results": await _each(await _targets(call), work)}


async def _list(call: ServiceCall) -> ServiceResponse:
    async def work(c: FrameCoordinator) -> dict[str, Any]:
        state = c.data
        return {"current": state.current, "art_mode": state.art_mode, "count": len(state.library),
                "artworks": [c.describe(a.content_id) for a in state.library]}
    return {"results": await _each(await _targets(call), work)}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    def add(name: str, handler, schema: vol.Schema, response: SupportsResponse = SupportsResponse.OPTIONAL) -> None:
        hass.services.async_register(DOMAIN, name, handler, schema=schema, supports_response=response)

    add(SERVICE_SEND_PICTURE, _send_picture, SEND_PICTURE_SCHEMA)
    add(SERVICE_CHECK_PICTURE, _check_picture, CHECK_PICTURE_SCHEMA, SupportsResponse.ONLY)
    add(SERVICE_SEND_COLLAGE, _send_collage, SEND_COLLAGE_SCHEMA)
    add(SERVICE_SEND_WALL, _send_wall, SEND_WALL_SCHEMA)
    add(SERVICE_SEND_GALLERY, _send_gallery, SEND_GALLERY_SCHEMA)
    add(SERVICE_SEARCH_GALLERY, _search_gallery, SEARCH_GALLERY_SCHEMA, SupportsResponse.ONLY)
    add(SERVICE_SEND_MUSEUM, _old_name, SEND_MUSEUM_SCHEMA)
    add(SERVICE_SEARCH_MUSEUMS, _old_name, SEARCH_MUSEUMS_SCHEMA, SupportsResponse.ONLY)
    add(SERVICE_SHOW, _show, SHOW_SCHEMA)
    add(SERVICE_SHOW_RANDOM, _show_random, SHOW_RANDOM_SCHEMA)
    add(SERVICE_DELETE, _delete, DELETE_SCHEMA)
    add(SERVICE_FAVORITE, _favorite, FAVORITE_SCHEMA)
    add(SERVICE_MATTE, _matte, MATTE_SCHEMA)
    add(SERVICE_ROTATION, _rotation, ROTATION_SCHEMA)
    add(SERVICE_LIST, _list, LIST_SCHEMA, SupportsResponse.ONLY)
