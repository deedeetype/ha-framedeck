"""The FrameDeck gallery (replaces the museums), offline.

The rules give the same answers as the iPhone (FrameLogic/Gallery.swift) for the same extract of the published
catalogue: fixtures/gallery/ios_parity.json was produced by the iPhone's own code. The HTTP session is a fake.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from custom_components.framedeck.art import gallery as g

FX = Path(__file__).parent / "fixtures" / "gallery"
BASE = g.DEFAULT_BASE
JPEG = b"\xff\xd8\xff\xe0" + b"x" * 200


class _Content:
    def __init__(self, body: bytes) -> None:
        self._body = body

    async def iter_chunked(self, n: int):
        for i in range(0, len(self._body), n):
            yield self._body[i:i + n]


class _Response:
    def __init__(self, status: int, body: bytes = b"") -> None:
        self.status, self.content = status, _Content(body)

    async def __aenter__(self) -> _Response:
        return self

    async def __aexit__(self, *exc: Any) -> bool:
        return False


class FakeSession:
    """Serves the catalogue extract and any file of it. ``down`` makes every request fail with a 503."""

    def __init__(self, catalog: bytes | None = None, files: dict[str, bytes] | None = None) -> None:
        self.catalog = catalog if catalog is not None else (FX / "catalog.json").read_bytes()
        self.files = files or {}
        self.calls: list[str] = []
        self.headers_seen: list[dict] = []
        self.down = False

    def get(self, url: str, headers: dict | None = None, timeout: Any = None) -> _Response:
        self.calls.append(url)
        self.headers_seen.append(headers or {})
        if self.down:
            return _Response(503)
        if url.endswith("/catalog.json"):
            return _Response(200, self.catalog)
        path = url.split("/gallery/v1/", 1)[-1]
        if path in self.files:
            return _Response(200, self.files[path])
        if path.startswith("art/"):
            return _Response(200, JPEG)
        return _Response(404)


@pytest.fixture
def cat() -> g.Catalog:
    return g.decode(json.loads((FX / "catalog.json").read_text()))


@pytest.fixture
def ios() -> dict:
    return json.loads((FX / "ios_parity.json").read_text())


def test_decodes_the_published_shape(cat):
    assert len(cat.works) == 200 and cat.base_url == BASE and cat.collections
    assert any(w.orientation == "portrait" and w.size == (2160, 3840) for w in cat.works)
    assert g.join(BASE, "art/a b.jpg") == "https://downloads.apps.labwyze.com/gallery/v1/art/a%20b.jpg"
    w = cat.works[0]
    d = w.describe(BASE, "fr")
    assert d["key"] == "gallery:" + w.id and d["thumb_url"].startswith(BASE + "thumbs/") and d["license"] == "Public domain"


def test_broken_entries_are_skipped_and_empty_is_an_error():
    c = g.decode({"works": [{"id": "x"}, {"id": "ok", "file": "art/ok.jpg", "thumb": "thumbs/ok.webp", "description": "plain"}]})
    assert [w.id for w in c.works] == ["ok"] and c.works[0].description == {"en": "plain"}
    for bad in ({"works": []}, [], "nope"):
        with pytest.raises(g.GalleryError):
            g.decode(bad)


def test_search_like_the_iphone(cat, ios):
    for q, ids in ios["search"].items():
        assert [w.id for w in g.search(cat.works, q, cat.collections)[:12]] == ids, q
    assert g.fold("Hokusaï ÉTÉ") == "hokusai ete"


def test_picture_of_the_day_like_the_iphone(cat, ios):
    for d, land, por in ios["days"]:
        day = dt.date(2026, 1, 1) + dt.timedelta(days=int(d))
        assert g.picture_of_the_day(cat.works, day).id == land
        assert g.picture_of_the_day(cat.works, day, portrait=True).id == por
    n = sum(w.orientation != "portrait" for w in cat.works)
    assert len({g.picture_of_the_day(cat.works, dt.date(2026, 1, 1) + dt.timedelta(days=i)).id for i in range(n)}) == n


def test_featured_and_rows_like_the_iphone(cat, ios):
    assert [c.id for c in g.featured(cat.collections)] == ios["featured"]
    assert [w.id for w in g.row(g.in_collection(cat.works, "sea"))] == ios["row_sea"]


async def test_catalogue_is_read_once_and_kept_when_the_server_fails():
    s = FakeSession()
    gal = g.Gallery(s, version="9.9")
    first = await gal.catalog()
    await gal.catalog()
    assert s.calls == [BASE + "catalog.json"] and "FrameDeck-HA/9.9" in s.headers_seen[0]["User-Agent"]
    s.down = True
    assert await gal.catalog(force=True) is first           # the last good catalogue keeps serving
    with pytest.raises(g.GalleryError, match="503"):
        await g.Gallery(s).catalog()                        # nothing to fall back on


async def test_pick_daily_random_and_download(cat):
    s = FakeSession()
    gal = g.Gallery(s)
    day = dt.date(2026, 12, 2)
    daily = await gal.pick(daily=True, date=day)
    assert daily.id == g.picture_of_the_day(cat.works, day).id      # the same as every FrameDeck app today
    portrait = await gal.pick(daily=True, date=day, orientation="portrait")
    assert portrait.orientation == "portrait"
    a = await gal.pick("monet", seed=7)
    assert a.id == (await gal.pick("monet", seed=7)).id and a in await gal.find("monet")
    assert await gal.pick("zzzz") is None
    assert (await gal.pick(collection="sea", seed=1)).id in {w.id for w in g.in_collection(cat.works, "sea")}
    assert await gal.download(a) == JPEG and s.calls[-1] == g.join(BASE, a.file)
    assert (await gal.get(a.key)).id == a.id and (await gal.get(a.id)).id == a.id
    with pytest.raises(g.GalleryError):
        await gal.get("gallery:nope")
    s.files[a.file] = b"<html>not a picture</html>"
    with pytest.raises(g.GalleryError, match="did not send a picture"):
        await gal.download(a)


async def test_another_base_serves_its_own_files():
    s = FakeSession()
    gal = g.Gallery(s, base_url="http://mirror.local/gallery/v1/")
    w = (await gal.find("monet"))[0]
    await gal.download(w)
    assert s.calls[-1].startswith("http://mirror.local/gallery/v1/art/")
