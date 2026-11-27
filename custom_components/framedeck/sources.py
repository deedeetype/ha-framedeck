"""Where a picture comes from: a file, a folder, a web address, a media source, a camera or an image entity."""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import os
import random
import re
from dataclasses import dataclass
from pathlib import Path

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .coordinator import problem

MAX_BYTES = 150 * 1024 * 1024
PICTURE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif"}
PICKS = ("random", "newest", "oldest", "daily")
MAX_FILES = 50_000                       # a folder tree larger than this is cut short rather than read for minutes
ENTITY_ID = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")


@dataclass(slots=True)
class Picture:
    data: bytes
    label: str        # what to call it when nothing better is known (a file name, an entity id)
    origin: str       # kept with the picture: where it came from


def _list_folder(folder: Path) -> list[Path]:
    """The pictures of a folder and of its sub-folders. Hidden files and folders are left out."""
    found: list[Path] = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith((".", "@")))   # "@eaDir": thumbnails of a Synology NAS
        for name in sorted(files):
            if not name.startswith(".") and os.path.splitext(name)[1].lower() in PICTURE_SUFFIXES:
                found.append(Path(root, name))
                if len(found) >= MAX_FILES:
                    return found
    return found


def choose(files: list[Path], pick: str, count: int, seed: str = "") -> list[Path]:
    """``count`` files out of a folder. ``daily``: the same ones all day, others tomorrow."""
    if pick in ("newest", "oldest"):
        ordered = sorted(files, key=lambda p: p.stat().st_mtime, reverse=pick == "newest")
        return ordered[:count]
    rng = random.Random()
    if pick == "daily":
        rng.seed(int.from_bytes(hashlib.sha256(f"{dt.date.today().isoformat()}|{seed}".encode()).digest()[:8], "big"))
    return rng.sample(files, min(count, len(files)))


def _read_path(hass: HomeAssistant, value: str, pick: str, count: int) -> list[Picture]:
    """Blocking. A file gives one picture; a folder gives ``count`` of its pictures."""
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path(hass.config.path(value))
    # allowed first: what is outside the allowed folders is refused the same way whether it exists or not
    if not hass.config.is_allowed_path(str(path)):
        raise problem("path_not_allowed", source=str(path))
    if not path.exists():
        raise problem("source_not_found", source=value)
    if path.is_dir():
        files = _list_folder(path)
        if not files:
            raise problem("folder_empty", source=str(path))
        chosen = choose(files, pick, count, seed=str(path))
    else:
        chosen = [path]
    out = []
    for p in chosen:
        if p.stat().st_size > MAX_BYTES:
            raise problem("source_too_large", source=str(p))
        out.append(Picture(p.read_bytes(), p.stem, str(p)))
    return out


async def _download(hass: HomeAssistant, url: str) -> bytes:
    session = async_get_clientsession(hass)
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=60)) as r:
            if r.status != 200:
                raise problem("download_failed", source=url, detail=f"HTTP {r.status}")
            buf = bytearray()
            async for chunk in r.content.iter_chunked(1 << 16):
                buf += chunk
                if len(buf) > MAX_BYTES:
                    raise problem("source_too_large", source=url)
            return bytes(buf)
    except (aiohttp.ClientError, asyncio.TimeoutError) as err:
        raise problem("download_failed", source=url, detail=type(err).__name__) from err


async def _from_media_source(hass: HomeAssistant, media_id: str, entity_id: str | None) -> Picture:
    from homeassistant.components import media_source  # noqa: PLC0415  (optional component)
    from homeassistant.components.media_player import async_process_play_media_url  # noqa: PLC0415

    try:
        media = await media_source.async_resolve_media(hass, media_id, entity_id)
    except HomeAssistantError as err:
        raise problem("source_not_found", source=media_id) from err
    label = media_id.rsplit("/", 1)[-1].rsplit(".", 1)[0] or "picture"
    path = getattr(media, "path", None)
    if path is not None and await hass.async_add_executor_job(Path(path).is_file):
        return Picture(await hass.async_add_executor_job(Path(path).read_bytes), label, media_id)
    return Picture(await _download(hass, async_process_play_media_url(hass, media.url)), label, media_id)


async def _from_entity(hass: HomeAssistant, entity_id: str) -> Picture:
    domain = entity_id.split(".", 1)[0]
    try:
        if domain == "camera":
            from homeassistant.components import camera  # noqa: PLC0415

            image = await camera.async_get_image(hass, entity_id, timeout=15)
        elif domain == "image":
            from homeassistant.components import image as image_component  # noqa: PLC0415

            image = await image_component.async_get_image(hass, entity_id, timeout=15)
        else:
            raise problem("bad_source", source=entity_id)
    except HomeAssistantError as err:
        if getattr(err, "translation_domain", None) == "framedeck":
            raise
        raise problem("entity_no_picture", source=entity_id, detail=str(err)) from err
    state = hass.states.get(entity_id)
    return Picture(image.content, (state.name if state else entity_id), entity_id)


async def async_read(hass: HomeAssistant, source: str, *, pick: str = "random", count: int = 1,
                     entity_id: str | None = None) -> list[Picture]:
    """One source -> its picture(s). Only a folder can give more than one."""
    source = str(source or "").strip()
    if not source:
        raise problem("bad_source", source="(empty)")
    lowered = source.lower()
    if lowered.startswith("media-source://"):
        return [await _from_media_source(hass, source, entity_id)]
    if lowered.startswith(("http://", "https://")):
        name = source.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
        return [Picture(await _download(hass, source), name or "picture", source)]
    if lowered.startswith(("camera.", "image.")) and "/" not in source:
        return [await _from_entity(hass, source)]
    if ENTITY_ID.match(source) and source.rsplit(".", 1)[-1] not in {s.lstrip(".") for s in PICTURE_SUFFIXES}:
        raise problem("bad_source", source=source)       # an entity that cannot give a picture (sensor.x, light.y)
    return await hass.async_add_executor_job(_read_path, hass, source, pick if pick in PICKS else "random", max(1, count))


async def async_read_many(hass: HomeAssistant, sources: list[str], *, pick: str = "random", count: int = 6,
                          entity_id: str | None = None) -> list[Picture]:
    """Several sources -> up to ``count`` pictures. One folder alone fills all the places."""
    out: list[Picture] = []
    for i, source in enumerate(sources):
        left = count - len(out)
        if left <= 0:
            break
        share = left if i == len(sources) - 1 else 1
        out += await async_read(hass, source, pick=pick, count=share, entity_id=entity_id)
    return out[:count]
