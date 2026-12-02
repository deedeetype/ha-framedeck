"""The FrameDeck gallery: public-domain works already prepared for the Frame (3840x2160 or 2160x3840), served by
Labwyze's content server. Replaces the museums (same as FrameDeck 2.0 on the iPhone, Android and the Mac).

The rules (search, collections, picture of the day) are the iPhone's FrameLogic/Gallery.swift, word for word:
tests/test_gallery.py checks the answers against the iPhone's for the same extract of the real catalogue.

asyncio + aiohttp. Nothing here imports Home Assistant.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import random
import re
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import aiohttp

DEFAULT_BASE = "https://downloads.apps.labwyze.com/gallery/v1/"
CATALOG_MAX_AGE = 6 * 3600       # the catalogue changes rarely
MAX_DOWNLOAD = 60 * 1024 * 1024
PAGE = 24
USER_AGENT = "FrameDeck-HA/{version} (https://github.com/deedeetype/ha-framedeck; info@labwyze.com)"
KEY_PREFIX = "gallery:"


class GalleryError(Exception):
    """The gallery could not be reached, or sent something unusable."""


@dataclass(slots=True)
class Work:
    id: str
    title: str = ""
    artist: str = ""
    year: str = ""
    description: dict[str, str] = field(default_factory=dict)
    collections: list[str] = field(default_factory=list)
    file: str = ""
    thumb: str = ""
    orientation: str = "landscape"
    size: tuple[int, int] = (3840, 2160)

    @property
    def key(self) -> str:
        return KEY_PREFIX + self.id

    @property
    def label(self) -> str:
        return " - ".join(x for x in (self.artist, self.title) if x) or self.title or self.id

    @property
    def credit(self) -> str:
        """The second line of a label: artist and year."""
        return " · ".join(x for x in (self.artist, self.year) if x)

    def describe(self, base: str, lang: str = "en") -> dict[str, Any]:
        return {"key": self.key, "id": self.id, "title": self.title, "artist": self.artist, "year": self.year,
                "description": self.description.get(lang) or self.description.get("en") or "",
                "collections": list(self.collections), "orientation": self.orientation,
                "width": self.size[0], "height": self.size[1], "thumb_url": join(base, self.thumb),
                "license": "Public domain"}


@dataclass(slots=True)
class Collection:
    id: str
    name: dict[str, str]
    count: int

    def title(self, lang: str = "en") -> str:
        return self.name.get(lang) or self.name.get("en") or self.id


@dataclass(slots=True)
class Catalog:
    base_url: str
    collections: list[Collection]
    works: list[Work]

    def work(self, ident: str) -> Work | None:
        ident = ident[len(KEY_PREFIX):] if ident.startswith(KEY_PREFIX) else ident
        return next((w for w in self.works if w.id == ident), None)

    def collection(self, cid: str) -> Collection | None:
        return next((c for c in self.collections if c.id == cid), None)


def join(base: str, path: str) -> str:
    base = base if base.endswith("/") else base + "/"
    return base + "/".join(quote(p) for p in path.split("/"))


def decode(root: Any) -> Catalog:
    """A broken entry is skipped; a catalogue without any work is an error."""
    if not isinstance(root, dict):
        raise GalleryError("not a catalogue")
    works = []
    for w in root.get("works") or []:
        if not isinstance(w, dict) or not all(isinstance(w.get(k), str) for k in ("id", "file", "thumb")):
            continue
        d = w.get("description")
        desc = {k: v for k, v in d.items() if isinstance(v, str)} if isinstance(d, dict) else (
            {"en": d} if isinstance(d, str) else {})
        size = w.get("size")
        size = (int(size[0]), int(size[1])) if isinstance(size, list) and len(size) == 2 else (3840, 2160)
        works.append(Work(w["id"], w.get("title") or "", w.get("artist") or "", str(w.get("year") or ""), desc,
                          [c for c in (w.get("collections") or []) if isinstance(c, str)], w["file"], w["thumb"],
                          w.get("orientation") or "landscape", size))
    if not works:
        raise GalleryError("empty catalogue")
    cols = [Collection(c["id"], {k: v for k, v in (c.get("name") or {}).items() if isinstance(v, str)},
                       int(c.get("count") or 0))
            for c in (root.get("collections") or []) if isinstance(c, dict) and isinstance(c.get("id"), str)]
    return Catalog(root.get("base_url") or DEFAULT_BASE, cols, works)


# ------------------------------------------------------------------ rules (same as the iPhone, Android and the Mac)
def fold(s: str) -> str:
    """Lowercased, without accents: 'Hokusaï' finds 'Hokusai'."""
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()


def search(works: list[Work], query: str, collections: list[Collection] | None = None) -> list[Work]:
    """Every word must be found; the title, artist and year count most, then the collections, then the text."""
    words = [w for w in re.split(r"[ ,]", fold(query)) if w]
    if not words:
        return list(works)
    names = {c.id: fold(" ".join(c.name.values())) for c in (collections or [])}
    scored = []
    for i, w in enumerate(works):
        head = fold(f"{w.title} {w.artist} {w.year}")
        tags = " ".join(names.get(c, fold(c)) for c in w.collections)
        body = fold(" ".join(w.description.values()))
        score = 0
        for word in words:
            if word in head:
                score += 3
            elif word in tags:
                score += 2
            elif word in body:
                score += 1
            else:
                break
        else:
            scored.append((-score, i, w))
    return [w for _, _, w in sorted(scored, key=lambda t: (t[0], t[1]))]


def in_collection(works: list[Work], cid: str) -> list[Work]:
    return [w for w in works if cid in w.collections]


_M64 = (1 << 64) - 1


def _splitmix(seed: int):
    state = seed
    while True:
        state = (state + 0x9E3779B97F4A7C15) & _M64
        z = state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _M64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _M64
        yield z ^ (z >> 31)


def picture_of_the_day(works: list[Work], date: dt.date | None = None, portrait: bool = False) -> Work | None:
    """The same work for everybody on a given day, and no repeat before the whole list has been shown.
    When nothing has the asked orientation, the other one is used rather than nothing."""
    pool = sorted((w for w in works if (w.orientation == "portrait") == portrait), key=lambda w: w.id)
    if not pool:
        pool = sorted(works, key=lambda w: w.id)
    if not pool:
        return None
    day = max(0, ((date or dt.date.today()) - dt.date(2026, 1, 1)).days)
    rng = _splitmix(0x4672616D65446563)   # "FrameDec"
    order = list(range(len(pool)))
    for i in range(len(order) - 1, 0, -1):
        j = next(rng) % (i + 1)
        order[i], order[j] = order[j], order[i]
    return pool[order[day % len(order)]]


def featured(collections: list[Collection], minimum: int = 8) -> list[Collection]:
    return sorted((c for c in collections if c.count >= minimum), key=lambda c: -c.count)


def row(works: list[Work], limit: int = 12) -> list[Work]:
    """A row that does not show the same artist twice before every artist has had a turn."""
    seen: dict[str, int] = {}
    ranked = []
    for i, w in enumerate(works):
        n = seen.get(w.artist, 0)
        seen[w.artist] = n + 1
        ranked.append((n, i, w))
    return [w for _, _, w in sorted(ranked, key=lambda t: (t[0], t[1]))[:limit]]


def looks_like_picture(data: bytes) -> bool:
    return data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"


# ------------------------------------------------------------------ the service
class Gallery:
    """Catalogue, search, pick and download. One instance per Home Assistant, sharing its HTTP session."""

    def __init__(self, session: aiohttp.ClientSession, *, version: str = "0", base_url: str | None = None) -> None:
        self._session = session
        self._headers = {"User-Agent": USER_AGENT.format(version=version)}
        self._base = base_url or DEFAULT_BASE   # where catalog.json is; also used for the files (tests, mirrors)
        self._catalog: Catalog | None = None
        self._loaded_at = 0.0
        self._lock = asyncio.Lock()

    @property
    def base(self) -> str:
        return self._base

    async def _get(self, url: str, timeout: float) -> bytes:
        try:
            async with self._session.get(url, headers=self._headers,
                                         timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                if r.status != 200:
                    raise GalleryError(f"HTTP {r.status} from {url.split('/')[2]}")
                data = bytearray()
                async for chunk in r.content.iter_chunked(1 << 16):
                    data += chunk
                    if len(data) > MAX_DOWNLOAD:
                        raise GalleryError("file too large")
                return bytes(data)
        except asyncio.TimeoutError as err:
            raise GalleryError("the gallery did not answer in time") from err
        except aiohttp.ClientError as err:
            raise GalleryError(f"the gallery could not be reached ({err})") from err

    async def catalog(self, force: bool = False) -> Catalog:
        async with self._lock:
            if self._catalog is not None and not force and time.monotonic() - self._loaded_at < CATALOG_MAX_AGE:
                return self._catalog
            try:
                import json
                cat = decode(json.loads(await self._get(join(self._base, "catalog.json"), 30)))
            except GalleryError:
                if self._catalog is not None:   # keep serving the last good catalogue
                    return self._catalog
                raise
            except ValueError as err:
                if self._catalog is not None:
                    return self._catalog
                raise GalleryError(f"unreadable catalogue ({err})") from err
            # The files live next to the catalogue we were given (a test server, a mirror), else at its base_url.
            if self._base != DEFAULT_BASE:
                cat.base_url = self._base
            self._catalog, self._loaded_at = cat, time.monotonic()
            return cat

    async def find(self, query: str = "", collection: str | None = None) -> list[Work]:
        cat = await self.catalog()
        works = in_collection(cat.works, collection) if collection else cat.works
        return search(works, query, cat.collections) if query.strip() else list(works)

    async def get(self, key: str) -> Work:
        """A work from its key (``gallery:claude-monet-water-lilies``) or its bare id."""
        cat = await self.catalog()
        w = cat.work(key)
        if w is None:
            raise GalleryError(f"{key} is not in the gallery.")
        return w

    async def pick(self, query: str = "", *, collection: str | None = None, daily: bool = False,
                   seed: int | None = None, orientation: str | None = None,
                   date: dt.date | None = None) -> Work | None:
        """One work. ``daily``: the picture of the day among the matching works (the same on every TV, every
        FrameDeck app, all day). Otherwise at random; the same ``seed`` gives the same work."""
        found = await self.find(query, collection)
        if not found:
            return None
        portrait = orientation == "portrait"
        if daily:
            return picture_of_the_day(found, date, portrait=portrait)
        wanted = [w for w in found if (w.orientation == "portrait") == portrait] if orientation else found
        pool = wanted or found
        return pool[random.Random(seed).randrange(len(pool))]

    async def download(self, work: Work) -> bytes:
        """The 4K file, byte for byte: it is already made for the TV's screen."""
        cat = await self.catalog()
        data = await self._get(join(cat.base_url, work.file), 120)
        if not looks_like_picture(data):
            raise GalleryError("the gallery did not send a picture")
        return data
