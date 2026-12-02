"""One coordinator per TV: what the TV says, what Home Assistant sent to it, and every operation on it."""
from __future__ import annotations

import asyncio
import logging
import random
import time
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo, format_mac
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.ssl import get_default_no_verify_context

from .art import imaging, pipeline
from .art.pipeline import Recipe
from .const import (
    CLIENT_NAME,
    CONF_MAC,
    CONF_MODEL,
    CONF_TOKEN,
    CONF_USE_TLS,
    DEFAULT_KEEP_SENT,
    DEFAULT_ORIENTATION,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    EVENT_ARTWORK_CHANGED,
    EVENT_PICTURE_SENT,
    LIBRARY_EVERY,
    MANUFACTURER,
    MIN_SCAN_INTERVAL,
    OPT_KEEP_SENT,
    OPT_ORIENTATION,
    OPT_SCAN_INTERVAL,
    SETTINGS_EVERY,
    STORE_VERSION,
    THUMB_CACHE,
)
from .frame.tv import (
    Artwork,
    FrameError,
    FrameTV,
    Rotation,
    TVInfo,
    Unauthorized,
    wake_on_lan,
)

_LOGGER = logging.getLogger(__name__)

type FrameDeckConfigEntry = ConfigEntry[FrameCoordinator]


@dataclass(slots=True)
class FrameState:
    """What is known about one TV after a poll."""

    info: TVInfo | None = None
    power_on: bool = False                 # the TV answers and is not in standby
    art_mode: bool | None = None
    current: str | None = None             # id of the picture on screen
    library: list[Artwork] = field(default_factory=list)
    library_loaded: bool = False
    store_count: int = 0                   # Art Store pictures the TV lists (not ours to manage)
    brightness: int | None = None
    color_temperature: int | None = None   # colour tone, the Frame's scale -5 (warm) ... +5 (cool)
    settings: dict[str, Any] = field(default_factory=dict)
    rotation: Rotation = field(default_factory=Rotation)
    matte_types: list[str] = field(default_factory=list)
    matte_colors: list[str] = field(default_factory=list)
    api_version: str | None = None

    def get(self, content_id: str | None) -> Artwork | None:
        return next((a for a in self.library if a.content_id == content_id), None)


def tv_error(err: FrameError) -> HomeAssistantError:
    """A failure of the TV, as an error Home Assistant shows in the user's language."""
    return HomeAssistantError(translation_domain=DOMAIN, translation_key=f"tv_{err.code}",
                              translation_placeholders={"detail": str(err)})


def problem(key: str, **placeholders: Any) -> ServiceValidationError:
    """A mistake in what was asked (not a failure of the TV)."""
    return ServiceValidationError(translation_domain=DOMAIN, translation_key=key,
                                  translation_placeholders={k: str(v) for k, v in placeholders.items()})


class FrameCoordinator(DataUpdateCoordinator[FrameState]):
    """Polls one TV and carries out what is asked of it."""

    config_entry: FrameDeckConfigEntry

    def __init__(self, hass: HomeAssistant, entry: FrameDeckConfigEntry) -> None:
        seconds = max(MIN_SCAN_INTERVAL, int(entry.options.get(OPT_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)))
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {entry.title}",
                         update_interval=timedelta(seconds=seconds), always_update=False)
        self.tv = FrameTV(
            async_get_clientsession(hass, verify_ssl=False), entry.data[CONF_HOST],
            entry.data.get(CONF_PORT, DEFAULT_PORT), client_name=CLIENT_NAME, token=entry.data.get(CONF_TOKEN),
            on_token=self._token_changed, ssl_context=get_default_no_verify_context(),
            use_tls=entry.data.get(CONF_USE_TLS), log=lambda m: _LOGGER.debug("%s: %s", entry.title, m))
        self._store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self.meta: dict[str, Any] = {"sent": {}, "items": {}, "slots": {}}
        self._thumbs: OrderedDict[str, bytes] = OrderedDict()
        self._thumb_lock = asyncio.Lock()
        self._polls = 0
        self._art_failures = 0
        self._announced: str | None = None       # the picture the last "artwork changed" event was about
        self._announce_ready = False
        self._want_library = True
        self._want_settings = True
        self._rotation_reads = 0
        self.last_report: dict[str, Any] | None = None     # the check of the last picture sent
        self.last_sent_at: float | None = None

    # ------------------------------------------------------------------------------------------ identity
    @property
    def entry(self) -> FrameDeckConfigEntry:
        return self.config_entry

    @property
    def unique_id(self) -> str:
        return self.entry.unique_id or self.entry.entry_id

    @property
    def device_info(self) -> DeviceInfo:
        info = self.data.info if self.data else None
        mac = self.entry.data.get(CONF_MAC)
        return DeviceInfo(
            identifiers={(DOMAIN, self.unique_id)},
            connections={(CONNECTION_NETWORK_MAC, format_mac(mac))} if mac else set(),
            manufacturer=MANUFACTURER,
            name=self.entry.data.get(CONF_NAME) or self.entry.title,
            model=(info.model if info else None) or self.entry.data.get(CONF_MODEL),
            sw_version=info.firmware if info else None,
        )

    @property
    def target(self) -> tuple[int, int]:
        """The screen, in pixels, the way it hangs on the wall."""
        w, h = 3840, 2160
        res = self.data.info.resolution if self.data and self.data.info else None
        if res and "x" in res:
            try:
                a, b = (int(x) for x in res.lower().split("x", 1))
                if a >= 640 and b >= 360:
                    w, h = max(a, b), min(a, b)
            except ValueError:
                pass
        return (h, w) if self.entry.options.get(OPT_ORIENTATION, DEFAULT_ORIENTATION) == "portrait" else (w, h)

    @callback
    def _token_changed(self, token: str) -> None:
        if token != self.entry.data.get(CONF_TOKEN):
            self.hass.config_entries.async_update_entry(self.entry, data={**self.entry.data, CONF_TOKEN: token})

    # ------------------------------------------------------------------------------------------ storage
    async def async_load(self) -> None:
        stored = await self._store.async_load()
        if isinstance(stored, dict):
            for key in ("sent", "items", "slots"):
                if isinstance(stored.get(key), dict):
                    self.meta[key] = stored[key]

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(lambda: self.meta, 2)

    async def async_remove_store(self) -> None:
        await self._store.async_remove()

    def title_of(self, content_id: str | None) -> str | None:
        """The name Home Assistant knows a picture by (the TV itself only has ids)."""
        if not content_id:
            return None
        item = self.meta["items"].get(content_id) or {}
        return item.get("title") or None

    def describe(self, content_id: str | None) -> dict[str, Any]:
        item = dict(self.meta["items"].get(content_id or "") or {})
        art = self.data.get(content_id) if self.data else None
        return {
            "content_id": content_id,
            "title": item.get("title"),
            "subtitle": item.get("subtitle"),
            "source": item.get("source"),
            "sent_by_home_assistant": bool(item),
            "matte": art.matte_id if art else None,
            "favorite": art.favorite if art else None,
            "width": art.width if art else None,
            "height": art.height if art else None,
        }

    def _forget_missing(self, ids: set[str]) -> None:
        """Drop what Home Assistant remembers about pictures that are no longer on the TV."""
        items = self.meta["items"]
        gone = [cid for cid in items if cid not in ids]
        if not gone:
            return
        for cid in gone:
            items.pop(cid, None)
            self._thumbs.pop(cid, None)
        self.meta["sent"] = {sig: cid for sig, cid in self.meta["sent"].items() if cid in ids}
        self.meta["slots"] = {slot: cid for slot, cid in self.meta["slots"].items() if cid in ids}
        self._save()

    # ------------------------------------------------------------------------------------------ polling
    async def _async_update_data(self) -> FrameState:
        old = self.data or FrameState()
        info = await self.tv.info(timeout=4.0)
        if info is None:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="tv_unreachable",
                               translation_placeholders={"detail": self.tv.host})
        new = replace(old, info=info, power_on=info.is_on)
        if not info.is_on:
            new.art_mode = False
            self._want_library = True      # things may have changed by the time it wakes up
            return new

        self._polls += 1
        try:
            if self._want_library or not old.library_loaded or self._polls % LIBRARY_EVERY == 0:
                await self._read_library(new)
            else:
                new.art_mode, new.current = await self.tv.status()
                if new.current and new.get(new.current) is None and not self._is_store(new.current):
                    await self._read_library(new)
            if self._want_settings or self._polls % SETTINGS_EVERY == 0:
                await self._read_settings(new)
            self._art_failures = 0
        except Unauthorized as err:
            raise ConfigEntryAuthFailed(translation_domain=DOMAIN, translation_key="tv_unauthorized",
                                        translation_placeholders={"detail": str(err)}) from err
        except FrameError as err:
            # The TV answers on the network but not on its Art channel: waking up, or busy. One miss is
            # normal; several in a row is a real problem.
            self._art_failures += 1
            _LOGGER.debug("%s: Art channel: %s (%d in a row)", self.entry.title, err, self._art_failures)
            if self._art_failures >= 3:
                raise UpdateFailed(translation_domain=DOMAIN, translation_key=f"tv_{err.code}",
                                   translation_placeholders={"detail": str(err)}) from err
            return new

        self._announce(new)
        return new

    def _announce(self, state: FrameState) -> None:
        """Fire "artwork changed" once per change, whoever made it: the remote, a phone, the TV's slideshow, or
        Home Assistant itself (whose own changes are shown at once, before any poll sees them)."""
        if not state.library_loaded:
            return
        if not self._announce_ready:             # the first reading is where things stand, not a change
            self._announced, self._announce_ready = state.current, True
            return
        if not state.current or state.current == self._announced:
            return
        previous, self._announced = self._announced, state.current
        self.hass.bus.async_fire(EVENT_ARTWORK_CHANGED, {
            "entry_id": self.entry.entry_id, "name": self.entry.title, "previous": previous,
            **self.describe_in(state, state.current)})

    @staticmethod
    def _is_store(content_id: str) -> bool:
        return not content_id.startswith("MY_F")

    def describe_in(self, state: FrameState, content_id: str | None) -> dict[str, Any]:
        item = self.meta["items"].get(content_id or "") or {}
        art = state.get(content_id)
        return {"content_id": content_id, "title": item.get("title"), "source": item.get("source"),
                "favorite": art.favorite if art else None}

    async def _read_library(self, state: FrameState) -> None:
        lib = await self.tv.library()
        state.library, state.store_count = lib.mine, lib.store_count
        state.art_mode, state.current = lib.art_mode, lib.current
        state.library_loaded = True
        self._want_library = False
        self._forget_missing({a.content_id for a in lib.mine})
        if not state.matte_types:
            state.matte_types, state.matte_colors = await self.tv.matte_options()
        if state.api_version is None:
            try:
                state.api_version = await self.tv.api_version()
            except FrameError:
                state.api_version = None

    async def _read_settings(self, state: FrameState) -> None:
        settings = await self.tv.artmode_settings()
        if settings:
            state.settings = settings
        tone = settings.get("color_temperature") if settings else None
        try:
            state.color_temperature = int(tone) if tone is not None else None
        except (TypeError, ValueError):
            state.color_temperature = None
        value = settings.get("brightness") if settings else None
        try:
            state.brightness = int(value) if value is not None else await self.tv.brightness()
        except (TypeError, ValueError):
            state.brightness = await self.tv.brightness()
        # A TV that answers neither rotation command costs several seconds per read: ask it twice, then stop.
        if state.rotation.known or self._rotation_reads < 2:
            self._rotation_reads += 1
            rotation = await self.tv.read_rotation()
            if rotation.known:
                state.rotation = rotation
        self._want_settings = False

    async def async_refresh_soon(self, *, library: bool = False, settings: bool = False) -> None:
        self._want_library = self._want_library or library
        self._want_settings = self._want_settings or settings
        await self.async_request_refresh()

    async def _refresh_now(self, *, library: bool = False, settings: bool = False) -> None:
        self._want_library = self._want_library or library
        self._want_settings = self._want_settings or settings
        await self.async_refresh()

    def _patch(self, **changes: Any) -> None:
        """Show a change at once (the next poll confirms it)."""
        if self.data is not None:
            self.async_set_updated_data(replace(self.data, **changes))
            self._announce(self.data)

    # ------------------------------------------------------------------------------------------ thumbnails
    def cached_thumbnail(self, content_id: str) -> bytes | None:
        data = self._thumbs.get(content_id)
        if data is not None:
            self._thumbs.move_to_end(content_id)
        return data

    def _remember_thumbnail(self, content_id: str, data: bytes) -> None:
        self._thumbs[content_id] = data
        self._thumbs.move_to_end(content_id)
        while len(self._thumbs) > THUMB_CACHE:
            self._thumbs.popitem(last=False)

    async def async_thumbnail(self, content_id: str) -> bytes | None:
        """A JPEG of one picture stored on the TV. Asked once, then kept in memory."""
        if (data := self.cached_thumbnail(content_id)) is not None:
            return data
        async with self._thumb_lock:
            if (data := self.cached_thumbnail(content_id)) is not None:
                return data
            try:
                got = await self.tv.thumbnails([content_id])
            except FrameError as err:
                _LOGGER.debug("%s: thumbnail %s: %s", self.entry.title, content_id, err)
                return None
            raw = got.get(content_id)
            if not raw:
                return None
            data = await self.hass.async_add_executor_job(imaging.thumbnail, raw)
            if data:
                self._remember_thumbnail(content_id, data)
            return data

    async def async_warm_thumbnails(self, ids: list[str]) -> None:
        """Fetch several thumbnails in the TV's batches (the media browser opens much faster)."""
        missing = [c for c in ids if c not in self._thumbs]
        if not missing:
            return

        async def keep(got: dict[str, bytes]) -> None:
            for cid, raw in got.items():
                data = await self.hass.async_add_executor_job(imaging.thumbnail, raw)
                if data:
                    self._remember_thumbnail(cid, data)

        async with self._thumb_lock:
            try:
                await self.tv.thumbnails([c for c in missing if c not in self._thumbs], progress=keep)
            except FrameError as err:
                _LOGGER.debug("%s: thumbnails: %s", self.entry.title, err)

    # ------------------------------------------------------------------------------------------ power
    def _require_data(self) -> FrameState:
        if self.data is None:
            raise problem("not_ready", name=self.entry.title)
        return self.data

    async def async_wake(self, wait: float = 25.0) -> bool:
        """Bring a TV out of standby: magic packet, then the power key. True when it answers as "on"."""
        state = self._require_data()
        if state.power_on:
            return True
        mac = self.entry.data.get(CONF_MAC)
        if mac:
            try:
                await self.hass.async_add_executor_job(wake_on_lan, mac)
            except (OSError, ValueError) as err:
                _LOGGER.debug("%s: wake-on-LAN: %s", self.entry.title, err)
        try:
            await self.tv.press_key("KEY_POWER")
        except FrameError as err:
            _LOGGER.debug("%s: power key: %s", self.entry.title, err)
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            info = await self.tv.info(timeout=2.0)
            if info is not None and info.is_on:
                await self._refresh_now(library=True, settings=True)
                return True
            await asyncio.sleep(1.5)
        return False

    async def async_screen_off(self) -> None:
        """Switch the screen off (the TV stays reachable). A short press would only toggle Art Mode."""
        try:
            await self.tv.screen_off()
        except FrameError as err:
            raise tv_error(err) from err
        self._patch(art_mode=False, power_on=False)
        await self.async_refresh_soon()

    async def async_set_art_mode(self, on: bool) -> None:
        if on and not self._require_data().power_on and not await self.async_wake():
            raise problem("did_not_wake", name=self.entry.title)
        try:
            await self.tv.set_art_mode(on)
        except FrameError as err:
            raise tv_error(err) from err
        self._patch(art_mode=on)
        await self.async_refresh_soon()

    # ------------------------------------------------------------------------------------------ settings
    async def async_set_brightness(self, value: int) -> None:
        try:
            await self.tv.set_brightness(value)
        except FrameError as err:
            raise tv_error(err) from err
        self._patch(brightness=max(1, min(10, int(value))))

    async def async_set_color_temperature(self, value: int) -> None:
        try:
            await self.tv.set_color_temperature(value)
        except FrameError as err:
            raise tv_error(err) from err
        self._patch(color_temperature=max(-5, min(5, int(value))))

    async def async_set_rotation(self, minutes: int | None = None, shuffle: bool | None = None) -> bool:
        """Change the TV's own slideshow. Returns whether the TV confirmed it (some never do, and still obey)."""
        now = self._require_data().rotation
        minutes = now.minutes if minutes is None else max(0, int(minutes))
        shuffle = now.shuffle if shuffle is None else bool(shuffle)
        try:
            rotation, confirmed = await self.tv.set_rotation(minutes, shuffle)
        except FrameError as err:
            raise tv_error(err) from err
        self._patch(rotation=rotation)
        return confirmed

    # ------------------------------------------------------------------------------------------ library
    async def async_show(self, content_id: str) -> bool:
        """Put a stored picture on screen. True when the TV confirms it is displayed."""
        try:
            result = await self.tv.show(content_id)
        except FrameError as err:
            if err.code == "gone":
                await self.async_refresh_soon(library=True)
            raise tv_error(err) from err
        self._patch(current=result.current or content_id, art_mode=True)
        await self.async_refresh_soon()
        return result.shown

    def _neighbour(self, step: int) -> str:
        state = self._require_data()
        ids = [a.content_id for a in state.library]
        if not ids:
            raise problem("library_empty", name=self.entry.title)
        if state.current in ids:
            return ids[(ids.index(state.current) + step) % len(ids)]
        return ids[0 if step > 0 else -1]

    async def async_next(self) -> bool:
        return await self.async_show(self._neighbour(1))

    async def async_previous(self) -> bool:
        return await self.async_show(self._neighbour(-1))

    async def async_random(self, *, favorites_only: bool = False) -> bool:
        state = self._require_data()
        pool = [a.content_id for a in state.library if a.favorite or not favorites_only]
        if not pool:
            raise problem("library_empty", name=self.entry.title)
        others = [c for c in pool if c != state.current] or pool
        return await self.async_show(random.choice(others))

    async def async_delete(self, ids: list[str]) -> tuple[list[str], list[str]]:
        """(deleted, still on the TV)."""
        ids = list(dict.fromkeys(ids))
        if not ids:
            return [], []
        try:
            deleted, kept = await self.tv.delete(ids)
        except FrameError as err:
            raise tv_error(err) from err
        await self._refresh_now(library=True)
        return deleted, kept

    async def async_set_favorite(self, content_id: str, on: bool) -> None:
        try:
            await self.tv.set_favourite(content_id, on)
        except FrameError as err:
            raise tv_error(err) from err
        await self._refresh_now(library=True)

    async def async_change_matte(self, ids: list[str], matte: str) -> tuple[list[str], dict[str, str]]:
        """(changed, {id: why not})."""
        self.check_matte(matte)
        try:
            changed, refused = await self.tv.change_matte(ids, matte)
        except FrameError as err:
            raise tv_error(err) from err
        await self.async_refresh_soon(library=True)
        return changed, refused

    def check_matte(self, matte: str | None) -> str:
        """``none`` or ``type_colour``, both among what this TV offers (when it told us)."""
        matte = (matte or "none").strip().lower()
        if matte == "none":
            return matte
        kind, colour = imaging.parse_matte(matte)
        state = self.data
        types = state.matte_types if state and state.matte_types else None
        colours = state.matte_colors if state and state.matte_colors else None
        if not colour or (types and kind not in types) or (colours and colour not in colours):
            raise problem("unknown_matte", matte=matte, types=", ".join(types or []), colors=", ".join(colours or []))
        return matte

    # ------------------------------------------------------------------------------------------ sending
    async def async_check(self, data: bytes, matte: str | None = "none") -> imaging.Report:
        return await self.hass.async_add_executor_job(imaging.analyze, data, self.target, matte)

    async def async_send(self, data: bytes, recipe: Recipe, *, show: bool = True, slot: str | None = None,
                         min_quality: str | None = None, source: str | None = None, reuse: bool = True) -> dict[str, Any]:
        """Check, prepare and send one picture; optionally show it.

        ``slot``: a named place (``doorbell``, ``artwork_of_the_day``...). A picture sent to a slot replaces the
        previous one sent to the same slot, which is then deleted from the TV: no pile of old snapshots.
        ``reuse``: the same picture prepared the same way is not sent twice; the one on the TV is shown.
        """
        state = self._require_data()
        if not state.power_on:
            if not show or not await self.async_wake():
                raise problem("tv_asleep", name=self.entry.title)
        recipe.matte = self.check_matte(recipe.matte)
        if recipe.theme:
            recipe.matte = "none"            # a seasonal frame is part of the picture: no TV matte around it
        target = self.target
        try:
            prepared, report = await self.hass.async_add_executor_job(pipeline.build, data, target, recipe)
        except imaging.ImageError as err:
            raise problem("unreadable_picture", detail=str(err)) from err
        except ValueError as err:
            raise problem("bad_option", detail=str(err)) from err
        if not report.meets(min_quality):
            raise problem("quality_too_low", quality=report.quality, minimum=min_quality,
                          width=report.width, height=report.height)

        signature = recipe.signature(data, target)
        known = {a.content_id for a in self._require_data().library}
        content_id = self.meta["sent"].get(signature) if reuse else None
        reused = bool(content_id and content_id in known)
        try:
            if not reused:
                content_id = await self.tv.upload(prepared.data, file_type=prepared.file_type, matte=recipe.matte)
            shown = False
            if show:
                shown = (await self.tv.show(content_id)).shown
        except FrameError as err:
            raise tv_error(err) from err

        now = dt_util.utcnow().isoformat()
        if not reused:
            thumb = await self.hass.async_add_executor_job(imaging.thumbnail, prepared.data)
            if thumb:
                self._remember_thumbnail(content_id, thumb)
        item = self.meta["items"].setdefault(content_id, {"sent_at": now})
        item.update({k: v for k, v in (("title", recipe.title), ("subtitle", recipe.subtitle), ("source", source),
                                       ("signature", signature)) if v})
        item["last_used"] = now
        self.meta["sent"][signature] = content_id
        replaced: str | None = None
        if slot:
            previous = self.meta["slots"].get(slot)
            self.meta["slots"][slot] = content_id
            if previous and previous != content_id and previous in known:
                replaced = previous
        self._save()

        doomed = ([replaced] if replaced else []) + self._beyond_keep_limit(content_id, exclude=replaced)
        if doomed:
            try:
                await self.tv.delete(doomed)
            except FrameError as err:
                _LOGGER.debug("%s: could not delete %s: %s", self.entry.title, doomed, err)
        self.last_report = report.as_dict()        # before the refresh: the entities read it when they are told
        self.last_sent_at = time.time()
        await self._refresh_now(library=True)

        result = {
            "content_id": content_id, "reused": reused, "shown": shown, "replaced": replaced,
            "fit": prepared.fit, "matte": recipe.matte, "sent_width": prepared.width, "sent_height": prepared.height,
            "sent_bytes": len(prepared.data), "notes": prepared.notes, "quality": report.quality,
            "sharpness": report.sharp_fill if prepared.fit in ("fill", "keep") else report.sharp_fit,
            "crop_loss": report.crop_loss if prepared.fit == "fill" else 0.0, "report": report.as_dict(),
        }
        self.hass.bus.async_fire(EVENT_PICTURE_SENT, {
            "entry_id": self.entry.entry_id, "name": self.entry.title, "title": recipe.title or None,
            "source": source, "slot": slot, **{k: result[k] for k in ("content_id", "reused", "shown", "quality")}})
        return result

    async def async_send_prepared(self, prepared: imaging.Prepared, *, title: str = "", subtitle: str = "",
                                  source: str | None = None, show: bool = True, slot: str | None = None,
                                  matte: str = "none") -> dict[str, Any]:
        """Send bytes that are already laid out for this screen (a collage, one panel of a wall)."""
        state = self._require_data()
        if not state.power_on:
            if not show or not await self.async_wake():
                raise problem("tv_asleep", name=self.entry.title)
        known = {a.content_id for a in self._require_data().library}
        try:
            content_id = await self.tv.upload(prepared.data, file_type=prepared.file_type, matte=self.check_matte(matte))
            shown = (await self.tv.show(content_id)).shown if show else False
        except FrameError as err:
            raise tv_error(err) from err
        now = dt_util.utcnow().isoformat()
        thumb = await self.hass.async_add_executor_job(imaging.thumbnail, prepared.data)
        if thumb:
            self._remember_thumbnail(content_id, thumb)
        self.meta["items"][content_id] = {k: v for k, v in (("title", title), ("subtitle", subtitle), ("source", source),
                                                            ("sent_at", now), ("last_used", now)) if v}
        replaced: str | None = None
        if slot:
            previous = self.meta["slots"].get(slot)
            self.meta["slots"][slot] = content_id
            if previous and previous != content_id and previous in known:
                replaced = previous
        self._save()
        doomed = ([replaced] if replaced else []) + self._beyond_keep_limit(content_id, exclude=replaced)
        if doomed:
            try:
                await self.tv.delete(doomed)
            except FrameError as err:
                _LOGGER.debug("%s: could not delete %s: %s", self.entry.title, doomed, err)
        await self._refresh_now(library=True)
        self.last_sent_at = time.time()
        self.hass.bus.async_fire(EVENT_PICTURE_SENT, {
            "entry_id": self.entry.entry_id, "name": self.entry.title, "title": title or None, "source": source,
            "slot": slot, "content_id": content_id, "reused": False, "shown": shown, "quality": None})
        return {"content_id": content_id, "reused": False, "shown": shown, "replaced": replaced, "fit": prepared.fit,
                "matte": matte, "sent_width": prepared.width, "sent_height": prepared.height,
                "sent_bytes": len(prepared.data), "notes": prepared.notes}

    def _beyond_keep_limit(self, just_sent: str, exclude: str | None = None) -> list[str]:
        """With the "keep the last N" option: the oldest pictures Home Assistant sent, beyond N.

        Never a favourite, never the picture on screen, never one that holds a slot, never one the user sent
        from elsewhere (Home Assistant only knows, and only deletes, its own).
        """
        keep = int(self.entry.options.get(OPT_KEEP_SENT, DEFAULT_KEEP_SENT) or 0)
        if keep <= 0 or self.data is None:
            return []
        on_tv = {a.content_id: a for a in self.data.library}
        slots = set(self.meta["slots"].values())
        ours = [(item.get("last_used") or item.get("sent_at") or "", cid) for cid, item in self.meta["items"].items()
                if cid in on_tv or cid == just_sent]
        ours.sort(reverse=True)
        doomed = []
        for _when, cid in ours[keep:]:
            art = on_tv.get(cid)
            if cid in (just_sent, exclude, self.data.current) or cid in slots or (art and art.favorite):
                continue
            doomed.append(cid)
        return doomed
