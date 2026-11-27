"""Open-access museum collections, without any API key: The Met, the Cleveland Museum of Art, the Rijksmuseum.

Only works their museum marks as public domain / CC0 are returned.

These services change without notice (the Met retired an endpoint in October 2026, the old keyed Rijksmuseum
API now answers 410), so every call is defensive: a museum that fails is reported and never hides the others.
The Art Institute of Chicago is deliberately absent: its image server refuses non-browser clients.

asyncio + aiohttp. Nothing here imports Home Assistant.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import random
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import quote, urlsplit

import aiohttp
from PIL import Image

PAGE = 24
BACK_OFF = 300.0   # seconds without contacting a service that answered 403 or 429
MAX_DOWNLOAD = 150 * 1024 * 1024
TARGET_W = 3840
THUMB_W = 640
SOURCES = {"met": "The Met", "cleveland": "Cleveland Museum of Art", "rijks": "Rijksmuseum"}
KINDS = ("paintings", "all")

# Wikimedia asks every client for a name and a contact in its User-Agent.
USER_AGENT = "FrameDeck-HA/{version} (https://github.com/deedeetype/ha-framedeck; info@labwyze.com)"

MET_SEARCH = "https://collectionapi.metmuseum.org/public/collection/v1.1/search"
MET_OBJECT = "https://collectionapi.metmuseum.org/public/collection/v1/objects/{id}"
CLEVELAND = "https://openaccess-api.clevelandart.org/api/artworks/"
CLEVELAND_FIELDS = "id,title,creation_date,url,images,creators,share_license_status"
RIJKS_SEARCH = "https://data.rijksmuseum.nl/search/collection"
RIJKS_ITEM = "https://id.rijksmuseum.nl/{id}"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
COMMONS_FILE = "https://commons.wikimedia.org/wiki/Special:FilePath/"
LD = {"Accept": "application/ld+json"}


class MuseumError(Exception):
    """A museum could not be reached, or sent something unusable."""


@dataclass(slots=True)
class Artwork:
    source: str
    id: str
    title: str = ""
    artist: str = ""
    date: str = ""
    page_url: str = ""
    license: str = "Public domain"
    thumb_url: str = ""
    image_urls: list[str] = field(default_factory=list)   # best first; the next ones are fallbacks
    width: int | None = None
    height: int | None = None

    @property
    def key(self) -> str:
        return f"{self.source}:{self.id}"

    @property
    def museum(self) -> str:
        return SOURCES.get(self.source, self.source)

    @property
    def label(self) -> str:
        return " - ".join(x for x in (self.artist, self.title) if x) or self.title or self.key

    @property
    def credit(self) -> str:
        """The second line of a museum label: artist, date, museum."""
        return " · ".join(x for x in (self.artist, self.date, self.museum) if x)

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.update(key=self.key, museum=self.museum)
        return d


@dataclass(slots=True)
class SearchResult:
    items: list[Artwork] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)   # {source: what went wrong}
    more: dict[str, bool] = field(default_factory=dict)    # {source: another page exists}


def _clean(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _qid(url: Any) -> str | None:
    m = re.search(r"/(Q\d+)\s*$", str(url or ""))
    return m.group(1) if m else None


def _as_int(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def parse_key(key: str) -> tuple[str, str]:
    source, _, ident = str(key or "").partition(":")
    if source not in SOURCES or not re.fullmatch(r"[\w.\-]+", ident or ""):
        raise MuseumError(f"Unknown artwork {key!r}. A key looks like met:436535.")
    return source, ident


def seed_for(*parts: Any) -> int:
    """A stable number from anything (a date, a TV name): the same parts always pick the same artwork."""
    return int.from_bytes(hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()[:8], "big")


class Museums:
    """Search, pick and download. One instance per Home Assistant, sharing its HTTP session."""

    def __init__(self, session: aiohttp.ClientSession, *, version: str = "0", concurrency: int = 6) -> None:
        self._session = session
        self._headers = {"User-Agent": USER_AGENT.format(version=version)}
        self._sem = asyncio.Semaphore(concurrency)   # be polite: a few requests in flight at most
        self._met_sem = asyncio.Semaphore(3)         # the Met blocks clients that ask too fast (403, seen live)
        self._blocked: dict[str, float] = {}         # host -> time before which it is left alone
        self._rijks: dict[tuple[str, str], dict] = {}
        self._met: dict[tuple[str, str], dict] = {}
        self._met_failures = 0
        self._known: dict[str, Artwork] = {}         # what a search returned, so that a key can be sent later

    # ------------------------------------------------------------------------------------------ http
    def _check_blocked(self, url: str) -> str:
        host = urlsplit(url).hostname or ""
        until = self._blocked.get(host, 0.0)
        if until > time.monotonic():
            raise MuseumError(f"{host} asked us to slow down; trying again in {int(until - time.monotonic()) + 1} s")
        return host

    def _note_status(self, host: str, status: int, retry_after: str | None) -> None:
        """A service that answers 403 or 429 is left alone for a while, instead of being asked again and again."""
        if status in (403, 429):
            try:
                wait = min(3600.0, max(BACK_OFF, float(retry_after or 0)))
            except ValueError:
                wait = BACK_OFF
            self._blocked[host] = time.monotonic() + wait

    async def _json(self, url: str, params: dict | None = None, headers: dict | None = None, timeout: float = 25) -> Any:
        host = self._check_blocked(url)
        sem = self._met_sem if "metmuseum.org" in host else self._sem
        try:
            async with sem:
                self._check_blocked(url)            # it may have been blocked while this request was waiting
                async with self._session.get(url, params=params, headers={**self._headers, **(headers or {})},
                                             timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                    if r.status != 200:
                        self._note_status(host, r.status, r.headers.get("Retry-After"))
                        raise MuseumError(f"HTTP {r.status} from {url.split('?')[0]}")
                    return await r.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            raise MuseumError(f"{type(e).__name__} from {url.split('?')[0]}") from e

    async def _bytes(self, url: str, timeout: float = 90) -> bytes:
        host = self._check_blocked(url)
        try:
            async with self._sem, self._session.get(url, headers=self._headers,
                                                    timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                if r.status != 200:
                    self._note_status(host, r.status, r.headers.get("Retry-After"))
                    raise MuseumError(f"HTTP {r.status} from {url.split('?')[0]}")
                buf = bytearray()
                async for chunk in r.content.iter_chunked(1 << 16):
                    buf += chunk
                    if len(buf) > MAX_DOWNLOAD:
                        raise MuseumError("the image is too large")
                return bytes(buf)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            raise MuseumError(f"{type(e).__name__} from {url.split('?')[0]}") from e

    # ------------------------------------------------------------------------------------------ The Met
    async def _met_ids(self, q: str, kind: str, offset: int, limit: int) -> tuple[list[int], int]:
        params: dict[str, Any] = {"q": q or "*", "hasImages": "true", "isPublicDomain": "true", "offset": offset, "limit": limit}
        if kind == "paintings":
            params["medium"] = "Paintings"
        d = await self._json(MET_SEARCH, params)
        return list(d.get("objectIDs") or []), int(d.get("total") or 0)

    async def _met_object(self, oid: Any, *, strict: bool = False) -> tuple[Artwork, str | None] | None:
        """``None``: not usable (not public domain, no image). With ``strict``, a network failure is raised
        instead of being counted as "not usable"."""
        try:
            o = await self._json(MET_OBJECT.format(id=oid))
        except MuseumError:
            if strict:
                raise
            self._met_failures += 1
            return None
        # the search filter lets works through that are not public domain (seen live): every object is re-checked
        if not isinstance(o, dict) or not o.get("isPublicDomain") or not o.get("primaryImage"):
            return None
        art = Artwork(source="met", id=str(o.get("objectID") or oid), title=_clean(o.get("title")),
                      artist=_clean(o.get("artistDisplayName")), date=_clean(o.get("objectDate")),
                      page_url=o.get("objectURL") or "", license="CC0 / Public domain",
                      thumb_url=o.get("primaryImageSmall") or o["primaryImage"], image_urls=[o["primaryImage"]])
        return art, _qid(o.get("objectWikidata_URL"))

    async def _met_finish(self, found: list[tuple[Artwork, str | None]]) -> list[Artwork]:
        """The Met's image server sometimes answers apps with a bot-check page instead of the picture (seen in
        November 2026). The same open-access images are on Wikimedia Commons, linked from the Met's own Wikidata
        entries: those are used first, the Met's own address stays as the fallback."""
        commons = await self._commons_images([q for _, q in found if q])
        out = []
        for art, qid in found:
            f = commons.get(qid or "")
            if f:
                art.thumb_url = f"{f}?width={THUMB_W}"
                art.image_urls.insert(0, f"{f}?width={TARGET_W}")
            out.append(art)
        return out

    async def _met_search(self, q: str, page: int, kind: str) -> tuple[list[Artwork], bool]:
        """The Met's search returns many works that turn out not to be public domain (for "monet", the whole
        first page, seen live). So ids are scanned further until the asked page is full, within reason."""
        st = self._met.setdefault((q, kind), {"items": [], "scanned": 0, "total": None})
        need = (page + 1) * PAGE
        scans = 0
        while len(st["items"]) < need and (st["total"] is None or st["scanned"] < st["total"]) and scans < 3:
            before = self._met_failures
            ids, st["total"] = await self._met_ids(q, kind, st["scanned"], PAGE)
            if not ids:
                st["total"] = st["scanned"]
                break
            found = [x for x in await asyncio.gather(*(self._met_object(i) for i in ids)) if x]
            if not found and self._met_failures - before >= len(ids):
                raise MuseumError("The Met does not answer")      # every object failed: say so, do not show "nothing"
            st["scanned"] += len(ids)
            st["items"] += await self._met_finish(found)
            scans += 1
        more = len(st["items"]) > need or st["scanned"] < (st["total"] or 0)
        return st["items"][page * PAGE:need], more

    async def _met_sample(self, q: str, kind: str, rng: random.Random, n: int) -> list[Artwork]:
        _, total = await self._met_ids(q, kind, 0, 1)
        if total <= 0:
            return []
        for _ in range(2):                                         # a draw can land on works that are not public domain
            ids, _ = await self._met_ids(q, kind, rng.randrange(max(1, total - n + 1)), n)
            found = [x for x in await asyncio.gather(*(self._met_object(i) for i in ids)) if x]
            if found:
                return await self._met_finish(found)
        return []

    async def _commons_images(self, qids: list[str]) -> dict[str, str]:
        """Wikidata item -> the address of its image on Wikimedia Commons (property P18). Never raises."""
        qids = [q for q in dict.fromkeys(qids) if re.fullmatch(r"Q\d+", q)]
        if not qids:
            return {}
        out: dict[str, str] = {}
        try:
            values = " ".join("wd:" + x for x in qids)
            query = f"SELECT ?item ?img WHERE {{ VALUES ?item {{ {values} }} ?item wdt:P18 ?img }}"
            d = await self._json(WIKIDATA_SPARQL, {"query": query, "format": "json"},
                                 headers={"Accept": "application/sparql-results+json"})
            for b in (d.get("results") or {}).get("bindings", []):
                qid = _qid((b.get("item") or {}).get("value"))
                img = str((b.get("img") or {}).get("value") or "")
                if qid and qid not in out and "/Special:FilePath/" in img:
                    out[qid] = COMMONS_FILE + img.split("/Special:FilePath/", 1)[1]
            return out
        except (MuseumError, AttributeError):   # the query service is down or busy: the plain API has the same claim
            pass
        try:
            d = await self._json(WIKIDATA_API, {"action": "wbgetentities", "ids": "|".join(qids[:50]),
                                                "props": "claims", "format": "json"})
            for qid, ent in (d.get("entities") or {}).items():
                for c in (ent.get("claims") or {}).get("P18", [])[:1]:
                    name = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
                    if isinstance(name, str) and name:
                        out[qid] = COMMONS_FILE + quote(name.replace(" ", "_"))
        except (MuseumError, AttributeError):
            pass
        return out

    # ------------------------------------------------------------------------------------------ Cleveland
    @staticmethod
    def _cleveland_item(o: dict) -> Artwork | None:
        img = o.get("images") or {}
        best = img.get("print") or img.get("web") or {}
        if not best.get("url") or str(o.get("share_license_status", "CC0")).upper() != "CC0":
            return None
        creators = o.get("creators") or []
        artist = _clean(re.sub(r"\s*\(.*$", "", creators[0].get("description", ""))) if creators else ""
        return Artwork(source="cleveland", id=str(o["id"]), title=_clean(o.get("title")), artist=artist,
                       date=_clean(o.get("creation_date")), page_url=o.get("url") or "", license="CC0",
                       thumb_url=(img.get("web") or {}).get("url") or best["url"], image_urls=[best["url"]],
                       width=_as_int(best.get("width")), height=_as_int(best.get("height")))

    def _cleveland_params(self, q: str, kind: str, skip: int, limit: int) -> dict[str, Any]:
        params: dict[str, Any] = {"has_image": 1, "cc0": 1, "skip": skip, "limit": limit, "fields": CLEVELAND_FIELDS}
        if q:
            params["q"] = q
        if kind == "paintings":
            params["type"] = "Painting"
        return params

    async def _cleveland_search(self, q: str, page: int, kind: str) -> tuple[list[Artwork], bool]:
        d = await self._json(CLEVELAND, self._cleveland_params(q, kind, page * PAGE, PAGE))
        total = int((d.get("info") or {}).get("total") or 0)
        return [a for a in map(self._cleveland_item, d.get("data") or []) if a], (page + 1) * PAGE < total

    async def _cleveland_sample(self, q: str, kind: str, rng: random.Random, n: int) -> list[Artwork]:
        d = await self._json(CLEVELAND, self._cleveland_params(q, kind, 0, 1))
        total = int((d.get("info") or {}).get("total") or 0)
        if total <= 0:
            return []
        d = await self._json(CLEVELAND, self._cleveland_params(q, kind, rng.randrange(max(1, total - n + 1)), n))
        return [a for a in map(self._cleveland_item, d.get("data") or []) if a]

    # ------------------------------------------------------------------------------------------ Rijksmuseum
    async def _rijks_ids(self, q: str, kind: str, need: int) -> tuple[list[str], bool]:
        """(addresses, no more pages). With a query: title matches then creator matches. Without: browse,
        following the page tokens (100 per page) until ``need`` addresses are known."""
        st = self._rijks.setdefault((q, kind), {"ids": [], "next": None, "started": False})
        base = {"imageAvailable": "true"}
        if kind == "paintings":
            base["type"] = "painting"

        def add(items: list) -> None:
            for it in items or []:
                if isinstance(it, dict) and it.get("id") and it["id"] not in st["ids"]:
                    st["ids"].append(it["id"])

        if q:
            if not st["started"]:
                st["started"] = True
                failures = 0
                for fld in ("title", "creator"):
                    try:
                        add((await self._json(RIJKS_SEARCH, {**base, fld: q})).get("orderedItems"))
                    except MuseumError:
                        failures += 1
                if failures == 2:
                    st["started"] = False
                    raise MuseumError("the Rijksmuseum search does not answer")
            return st["ids"], True
        while len(st["ids"]) < need and (not st["started"] or st["next"]):
            d = await self._json(st["next"]) if st["started"] else await self._json(RIJKS_SEARCH, base)
            st["started"] = True
            add(d.get("orderedItems"))
            st["next"] = (d.get("next") or {}).get("id")
        return st["ids"], not st["next"]

    async def _rijks_item(self, url: str) -> Artwork | None:
        """An object, then what it shows, then its digital image: three linked records, kept only if the image is
        marked public domain."""
        try:
            o = await self._json(url, headers=LD)
            names = o.get("identified_by") or []
            english = [n.get("content") for n in names
                       if any(str(lang.get("id", "")).endswith("300388277") for lang in n.get("language", []))]
            title = _clean((english or [n.get("content") for n in names if n.get("content")] or [""])[0])
            artist = ""
            for part in (o.get("produced_by") or {}).get("part", []):
                for who in part.get("carried_out_by", []):
                    for n in who.get("notation", []):
                        if n.get("@language") == "en":
                            artist = _clean(n.get("@value"))
            date = ""
            for n in ((o.get("produced_by") or {}).get("timespan") or {}).get("identified_by", []):
                if n.get("content"):
                    date = _clean(n["content"])
                    break
            shows = (o.get("shows") or [{}])[0].get("id")
            if not shows:
                return None
            vi = await self._json(shows, headers=LD)
            public = any("publicdomain" in str(c.get("id", "")) for r in vi.get("subject_to", [])
                         for c in r.get("classified_as", []))
            dig = (vi.get("digitally_shown_by") or [{}])[0].get("id")
            if not public or not dig:
                return None
            do = await self._json(dig, headers=LD)
            m = re.match(r"(https://iiif\.micr\.io/[^/]+)/", (do.get("access_point") or [{}])[0].get("id", ""))
            if not m:
                return None
            base = m.group(1)
            page = next((a.get("id") for s in o.get("subject_of", []) for dobj in s.get("digitally_carried_by", [])
                         for a in dobj.get("access_point", []) if "rijksmuseum.nl" in str(a.get("id", ""))), "")
            return Artwork(source="rijks", id=url.rsplit("/", 1)[-1], title=title, artist=artist, date=date,
                           page_url=page, license="Public domain", thumb_url=f"{base}/full/!{THUMB_W},{THUMB_W}/0/default.jpg",
                           image_urls=[f"{base}/full/!{TARGET_W},{TARGET_W}/0/default.jpg"])
        except (MuseumError, AttributeError, TypeError, KeyError, IndexError):
            return None

    async def _rijks_search(self, q: str, page: int, kind: str) -> tuple[list[Artwork], bool]:
        ids, exhausted = await self._rijks_ids(q, kind, (page + 1) * PAGE)
        chunk = ids[page * PAGE:(page + 1) * PAGE]
        items = [i for i in await asyncio.gather(*(self._rijks_item(u) for u in chunk)) if i]
        return items, (page + 1) * PAGE < len(ids) or not exhausted

    async def _rijks_sample(self, q: str, kind: str, rng: random.Random, n: int) -> list[Artwork]:
        ids, _ = await self._rijks_ids(q, kind, 100)
        if not ids:
            return []
        chosen = rng.sample(ids, min(n, len(ids)))
        return [i for i in await asyncio.gather(*(self._rijks_item(u) for u in chosen)) if i]

    # ------------------------------------------------------------------------------------------ public
    def _remember(self, items: list[Artwork]) -> None:
        if len(self._known) > 2000:
            self._known.clear()
        if len(self._met) > 40:
            self._met.clear()
        if len(self._rijks) > 40:
            self._rijks.clear()
        for it in items:
            self._known[it.key] = it

    @staticmethod
    def _sources(sources: list[str] | None) -> list[str]:
        return [s for s in (sources or []) if s in SOURCES] or list(SOURCES)

    async def search(self, query: str = "", *, sources: list[str] | None = None, kind: str = "paintings",
                     page: int = 0) -> SearchResult:
        """One page of results from each museum, interleaved. An empty query browses the collections."""
        q = _clean(query)
        kind = "all" if kind == "all" else "paintings"
        srcs = self._sources(sources)
        res = SearchResult()

        async def run(src: str) -> tuple[str, list[Artwork]]:
            try:
                items, more = await getattr(self, f"_{src}_search")(q, page, kind)
                res.more[src] = more
                return src, items
            except MuseumError as e:
                res.errors[src] = str(e)[:200]
                res.more[src] = False
                return src, []

        buckets = [items for _, items in await asyncio.gather(*(run(s) for s in srcs))]
        longest = max((len(b) for b in buckets), default=0)
        res.items = [b[n] for n in range(longest) for b in buckets if n < len(b)]   # no museum always first
        self._remember(res.items)
        return res

    async def pick(self, query: str = "", *, sources: list[str] | None = None, kind: str = "paintings",
                   seed: int | None = None, orientation: str | None = None) -> Artwork | None:
        """One artwork. The same ``seed`` gives the same one (as long as the museum's collection does not move),
        so "artwork of the day" can be the same on every TV, and different tomorrow.

        ``orientation`` (``landscape`` / ``portrait``) is honoured when the museum says how large the image is
        (Cleveland does; the others do not, and their works are not filtered).
        """
        q = _clean(query)
        kind = "all" if kind == "all" else "paintings"
        rng = random.Random(seed)
        srcs = self._sources(sources)
        rng.shuffle(srcs)
        for src in srcs:
            try:
                found = await getattr(self, f"_{src}_sample")(q, kind, rng, 8)
            except MuseumError:
                continue
            if orientation in ("landscape", "portrait"):
                wanted = [a for a in found if not (a.width and a.height) or (a.width >= a.height) == (orientation == "landscape")]
                found = wanted or found
            if found:
                self._remember(found)
                return found[rng.randrange(len(found))]
        return None

    async def get(self, key: str) -> Artwork:
        """An artwork from its key (``met:436535``, ``cleveland:135382``, ``rijks:200108369``)."""
        if key in self._known:
            return self._known[key]
        source, ident = parse_key(key)
        art: Artwork | None = None
        if source == "met":
            found = await self._met_object(ident, strict=True)
            art = (await self._met_finish([found]))[0] if found else None
        elif source == "cleveland":
            d = await self._json(CLEVELAND + ident, {"fields": CLEVELAND_FIELDS})
            art = self._cleveland_item(d.get("data") or {}) if isinstance(d.get("data"), dict) else None
        else:
            art = await self._rijks_item(RIJKS_ITEM.format(id=ident))
        if art is None:
            raise MuseumError(f"{key} was not found, or is not in the public domain.")
        self._remember([art])
        return art

    async def download(self, art: Artwork) -> bytes:
        """The large image, as the museum serves it. Tries each address in turn."""
        last: Exception | None = None
        for url in art.image_urls:
            try:
                data = await self._bytes(url)
            except MuseumError as e:
                last = e
                continue
            if looks_like_image(data):
                return data
            last = MuseumError("the museum sent a web page instead of the picture")
        raise MuseumError(str(last) if last else "This artwork has no image.")


def looks_like_image(data: bytes) -> bool:
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
        return True
    except Exception:  # noqa: BLE001
        return False
