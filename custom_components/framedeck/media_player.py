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
from .art import gallery as gallery_mod
from .art.pipeline import Recipe
from .const import (
    ATTR_CONTENT_ID,
    DEFAULT_FIT,
    DEFAULT_MATTE,
    OPT_DEFAULT_FIT,
    OPT_DEFAULT_MATTE,
    OPT_ORIENTATION,
)
from .coordinator import FrameCoordinator, FrameDeckConfigEntry, problem
from .entity import FrameEntity
from .services import gallery_lang, get_gallery

PARALLEL_UPDATES = 0

ROOT = "root"
MINE = "library"
FAVORITES = "favorites"
GALLERY = "artgallery"
ART = "art:"              # a picture stored on the TV: art:<content id>
WORK = "gallery:"         # a work of the FrameDeck gallery: gallery:<id>
COLLECTION = "collection:"  # one collection of the gallery: collection:<id>
ALL_WORKS = "collection:*"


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
        """A picture stored on the TV, a work of the gallery, or anything a picture can come from."""
        c = self.coordinator
        if media_id.startswith(ART):
            await c.async_show(media_id[len(ART):])
            return
        if media_id.startswith("MY_F") or (c.data and c.data.get(media_id)):
            await c.async_show(media_id)
            return
        if media_id.startswith(WORK) or media_id.startswith("museum:"):
            gallery = get_gallery(self.hass)
            try:
                art = await gallery.get(media_id.removeprefix("museum:"))
                data = await gallery.download(art)
            except gallery_mod.GalleryError as err:
                raise problem("gallery_failed", detail=str(err)) from err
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

    def _work_item(self, art: gallery_mod.Work, base: str) -> BrowseMedia:
        return BrowseMedia(media_class=MediaClass.IMAGE, media_content_id=art.key,
                           media_content_type=MediaType.IMAGE, title=art.label, can_play=True, can_expand=False,
                           thumbnail=gallery_mod.join(base, art.thumb))

    @staticmethod
    def _folder(content_id: str, title: str, children: list[BrowseMedia] | None = None, *,
                can_search: bool = False) -> BrowseMedia:
        return BrowseMedia(media_class=MediaClass.DIRECTORY, media_content_id=content_id,
                           media_content_type=MediaType.IMAGE, title=title, can_play=False, can_expand=True,
                           children=children, children_media_class=MediaClass.IMAGE, can_search=can_search)

    def _portrait(self) -> bool:
        return self.coordinator.entry.options.get(OPT_ORIENTATION) == "portrait"

    async def _catalog(self) -> gallery_mod.Catalog:
        try:
            return await get_gallery(self.hass).catalog()
        except gallery_mod.GalleryError as err:
            raise problem("gallery_failed", detail=str(err)) from err

    def _ordered(self, works: list[gallery_mod.Work]) -> list[gallery_mod.Work]:
        """A TV hung vertically sees the vertical works first."""
        return sorted(works, key=lambda w: 0 if w.orientation == "portrait" else 1) if self._portrait() else works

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
        if where == GALLERY:
            cat = await self._catalog()
            lang = gallery_lang(self.hass)
            day = gallery_mod.picture_of_the_day(cat.works, portrait=self._portrait())
            kids = [self._folder(ALL_WORKS, f"All works ({len(cat.works)})", can_search=True)]
            if day:
                item = self._work_item(day, cat.base_url)
                item.title = f"Picture of the day: {day.label}" if lang == "en" else f"L'œuvre du jour : {day.label}"
                kids.insert(0, item)
            kids += [self._folder(f"{COLLECTION}{col.id}", f"{col.title(lang)} ({col.count})", can_search=True)
                     for col in gallery_mod.featured(cat.collections, 1)]
            return self._folder(GALLERY, "FrameDeck Gallery", kids, can_search=True)
        if where.startswith(COLLECTION):
            cat = await self._catalog()
            cid = where[len(COLLECTION):]
            col = cat.collection(cid)
            if cid != "*" and col is None:
                raise problem("bad_source", source=where)
            works = cat.works if cid == "*" else gallery_mod.in_collection(cat.works, cid)
            title = "All works" if col is None else col.title(gallery_lang(self.hass))
            return self._folder(where, title, [self._work_item(w, cat.base_url) for w in self._ordered(works)],
                                can_search=True)
        favorites = sum(1 for a in data.library if a.favorite) if data else 0
        children = [self._folder(MINE, f"On this TV ({len(data.library) if data else 0})")]
        if favorites:
            children.append(self._folder(FAVORITES, f"Favorites ({favorites})"))
        children.append(self._folder(GALLERY, "FrameDeck Gallery", can_search=True))
        return self._folder(ROOT, c.entry.title, children, can_search=True)

    async def async_search_media(self, query: SearchMediaQuery) -> SearchMedia:
        """Searching the media browser searches the gallery (inside a collection: that collection only)."""
        where = query.media_content_id or ""
        cid = where[len(COLLECTION):] if where.startswith(COLLECTION) and where != ALL_WORKS else None
        cat = await self._catalog()
        try:
            found = await get_gallery(self.hass).find(query.search_query, cid)
        except gallery_mod.GalleryError as err:
            raise problem("gallery_failed", detail=str(err)) from err
        return SearchMedia(result=[self._work_item(w, cat.base_url) for w in found[:200]])

    async def async_get_browse_image(self, media_content_type: MediaType | str, media_content_id: str,
                                     media_image_id: str | None = None) -> tuple[bytes | None, str | None]:
        if not media_content_id.startswith(ART):
            return None, None
        image = await self.coordinator.async_thumbnail(media_content_id[len(ART):])
        return (image, "image/jpeg") if image else (None, None)
