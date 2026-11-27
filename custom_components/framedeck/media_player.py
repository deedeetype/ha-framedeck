"""The TV as a media player: Art Mode on and off, next and previous picture, and its gallery in the media browser."""
from __future__ import annotations

from typing import Any

from homeassistant.components.media_player import (
    BrowseMedia,
    MediaClass,
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.components.media_player.browse_media import SearchMedia, SearchMediaQuery
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import sources
from .art import museums as museums_mod
from .art.pipeline import Recipe
from .const import (
    ATTR_CONTENT_ID,
    DEFAULT_FIT,
    DEFAULT_MATTE,
    OPT_DEFAULT_FIT,
    OPT_DEFAULT_MATTE,
    OPT_MUSEUM_KIND,
    OPT_MUSEUMS,
)
from .coordinator import FrameCoordinator, FrameDeckConfigEntry, problem
from .entity import FrameEntity
from .services import get_museums

PARALLEL_UPDATES = 0

ROOT = "root"
MINE = "library"
FAVORITES = "favorites"
MUSEUMS = "museums"
ART = "art:"            # a picture stored on the TV: art:<content id>
MUSEUM = "museum:"      # a museum work: museum:<source>:<id>
MUSEUM_DIR = "museums:"  # one museum's collection: museums:<source>


async def async_setup_entry(hass: HomeAssistant, entry: FrameDeckConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([FrameMediaPlayer(entry.runtime_data)])


class FrameMediaPlayer(FrameEntity, MediaPlayerEntity):
    """The main entity of a TV."""

    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.TV
    _attr_media_content_type = MediaType.IMAGE
    _attr_supported_features = (
        MediaPlayerEntityFeature.TURN_ON | MediaPlayerEntityFeature.TURN_OFF | MediaPlayerEntityFeature.NEXT_TRACK
        | MediaPlayerEntityFeature.PREVIOUS_TRACK | MediaPlayerEntityFeature.PLAY_MEDIA
        | MediaPlayerEntityFeature.BROWSE_MEDIA | MediaPlayerEntityFeature.SEARCH_MEDIA
    )

    def __init__(self, coordinator: FrameCoordinator) -> None:
        super().__init__(coordinator, None)

    # ------------------------------------------------------------------------------------------ state
    @property
    def state(self) -> MediaPlayerState | None:
        data = self.coordinator.data
        if data is None or not data.power_on:
            return MediaPlayerState.OFF
        # Art Mode on: a picture is displayed. Art Mode off with the screen on: someone is watching TV.
        return MediaPlayerState.ON if data.art_mode else MediaPlayerState.IDLE

    @property
    def media_content_id(self) -> str | None:
        return self.coordinator.data.current if self.coordinator.data else None

    @property
    def media_title(self) -> str | None:
        data = self.coordinator.data
        if data is None or not data.art_mode or not data.current:
            return None
        return self.coordinator.title_of(data.current) or data.current

    @property
    def media_artist(self) -> str | None:
        data = self.coordinator.data
        item = self.coordinator.meta["items"].get(data.current or "") if data else None
        return (item or {}).get("subtitle")

    @property
    def media_image_hash(self) -> str | None:
        data = self.coordinator.data
        return data.current if data and data.art_mode and data.current else None

    async def async_get_media_image(self) -> tuple[bytes | None, str | None]:
        data = self.coordinator.data
        if data is None or not data.current:
            return None, None
        image = await self.coordinator.async_thumbnail(data.current)
        return (image, "image/jpeg") if image else (None, None)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        if data is None:
            return {}
        current = data.get(data.current)
        return {
            "art_mode": data.art_mode,
            ATTR_CONTENT_ID: data.current,
            "matte": current.matte_id if current else None,
            "favorite": current.favorite if current else None,
            "artworks": len(data.library),
            "sent_by_home_assistant": bool(self.coordinator.meta["items"].get(data.current or "")),
            "screen": "x".join(str(v) for v in self.coordinator.target),
        }

    # ------------------------------------------------------------------------------------------ commands
    async def async_turn_on(self) -> None:
        """Show the art: wake the TV if needed, then Art Mode."""
        await self.coordinator.async_set_art_mode(True)

    async def async_turn_off(self) -> None:
        """Switch the screen off. (To leave Art Mode and watch TV, use the Art Mode switch.)"""
        await self.coordinator.async_screen_off()

    async def async_media_next_track(self) -> None:
        await self.coordinator.async_next()

    async def async_media_previous_track(self) -> None:
        await self.coordinator.async_previous()

    def _recipe(self, **more: Any) -> Recipe:
        o = self.coordinator.entry.options
        return Recipe(fit=o.get(OPT_DEFAULT_FIT, DEFAULT_FIT), matte=o.get(OPT_DEFAULT_MATTE, DEFAULT_MATTE), **more)

    async def async_play_media(self, media_type: MediaType | str, media_id: str, **kwargs: Any) -> None:
        """A picture stored on the TV, a museum work, or anything a picture can come from."""
        c = self.coordinator
        if media_id.startswith(ART):
            await c.async_show(media_id[len(ART):])
            return
        if media_id.startswith("MY_F") or (c.data and c.data.get(media_id)):
            await c.async_show(media_id)
            return
        if media_id.startswith(MUSEUM):
            museums = get_museums(self.hass)
            try:
                art = await museums.get(media_id[len(MUSEUM):])
                data = await museums.download(art)
            except museums_mod.MuseumError as err:
                raise problem("museum_failed", detail=str(err)) from err
            await c.async_send(data, self._recipe(title=art.title or art.label, subtitle=art.credit), source=art.key)
            return
        picture = (await sources.async_read(self.hass, media_id, entity_id=self.entity_id))[0]
        await c.async_send(picture.data, self._recipe(title=picture.label), source=picture.origin)

    # ------------------------------------------------------------------------------------------ browsing
    def _art_item(self, content_id: str) -> BrowseMedia:
        c = self.coordinator
        art = c.data.get(content_id) if c.data else None
        title = c.title_of(content_id) or content_id
        if art and art.favorite:
            title = f"★ {title}"
        return BrowseMedia(media_class=MediaClass.IMAGE, media_content_id=f"{ART}{content_id}",
                           media_content_type=MediaType.IMAGE, title=title, can_play=True, can_expand=False,
                           thumbnail=self.get_browse_image_url(MediaType.IMAGE, f"{ART}{content_id}"))

    @staticmethod
    def _museum_item(art: museums_mod.Artwork) -> BrowseMedia:
        return BrowseMedia(media_class=MediaClass.IMAGE, media_content_id=f"{MUSEUM}{art.key}",
                           media_content_type=MediaType.IMAGE, title=art.label, can_play=True, can_expand=False,
                           thumbnail=art.thumb_url or None)

    @staticmethod
    def _folder(content_id: str, title: str, children: list[BrowseMedia] | None = None, *,
                can_search: bool = False) -> BrowseMedia:
        return BrowseMedia(media_class=MediaClass.DIRECTORY, media_content_id=content_id,
                           media_content_type=MediaType.IMAGE, title=title, can_play=False, can_expand=True,
                           children=children, children_media_class=MediaClass.IMAGE, can_search=can_search)

    def _museum_scope(self) -> tuple[list[str], str]:
        o = self.coordinator.entry.options
        return o.get(OPT_MUSEUMS) or list(museums_mod.SOURCES), o.get(OPT_MUSEUM_KIND) or "paintings"

    async def async_browse_media(self, media_content_type: MediaType | str | None = None,
                                 media_content_id: str | None = None) -> BrowseMedia:
        c = self.coordinator
        data = c.data
        where = media_content_id or ROOT
        if where in (MINE, FAVORITES):
            ids = [a.content_id for a in (data.library if data else []) if where == MINE or a.favorite]
            await c.async_warm_thumbnails(ids)
            title = "On this TV" if where == MINE else "Favorites"
            return self._folder(where, title, [self._art_item(i) for i in ids])
        if where == MUSEUMS:
            srcs, _ = self._museum_scope()
            return self._folder(MUSEUMS, "Museums", [
                self._folder(f"{MUSEUM_DIR}{s}", museums_mod.SOURCES[s]) for s in srcs], can_search=True)
        if where.startswith(MUSEUM_DIR):
            source = where[len(MUSEUM_DIR):]
            if source not in museums_mod.SOURCES:
                raise problem("bad_source", source=where)
            _, kind = self._museum_scope()
            res = await get_museums(self.hass).search("", sources=[source], kind=kind)
            if not res.items and res.errors:
                raise problem("museum_failed", detail=res.errors.get(source, ""))
            return self._folder(where, museums_mod.SOURCES[source], [self._museum_item(a) for a in res.items],
                                can_search=True)
        favorites = sum(1 for a in data.library if a.favorite) if data else 0
        children = [self._folder(MINE, f"On this TV ({len(data.library) if data else 0})")]
        if favorites:
            children.append(self._folder(FAVORITES, f"Favorites ({favorites})"))
        children.append(self._folder(MUSEUMS, "Museums", can_search=True))
        return self._folder(ROOT, c.entry.title, children, can_search=True)

    async def async_search_media(self, query: SearchMediaQuery) -> SearchMedia:
        """Searching the media browser searches the museums."""
        srcs, kind = self._museum_scope()
        where = query.media_content_id or ""
        if where.startswith(MUSEUM_DIR) and where[len(MUSEUM_DIR):] in museums_mod.SOURCES:
            srcs = [where[len(MUSEUM_DIR):]]
        res = await get_museums(self.hass).search(query.search_query, sources=srcs, kind=kind)
        if not res.items and res.errors:
            raise problem("museum_failed", detail="; ".join(res.errors.values()))
        return SearchMedia(result=[self._museum_item(a) for a in res.items])

    async def async_get_browse_image(self, media_content_type: MediaType | str, media_content_id: str,
                                     media_image_id: str | None = None) -> tuple[bytes | None, str | None]:
        if not media_content_id.startswith(ART):
            return None, None
        image = await self.coordinator.async_thumbnail(media_content_id[len(ART):])
        return (image, "image/jpeg") if image else (None, None)
