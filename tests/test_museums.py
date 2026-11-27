"""Museums: parsing and resilience, offline. The HTTP session is a fake; no request leaves the machine.

What the real services answered was checked by hand (see docs/museums.md); these tests pin how the code
copes when they answer something else.
"""
from __future__ import annotations

import io
from typing import Any

import pytest
from PIL import Image

from custom_components.framedeck.art import museums as m

MET_SEARCH = m.MET_SEARCH
MET_OBJ = "https://collectionapi.metmuseum.org/public/collection/v1/objects/"


def jpeg(w: int = 800, h: int = 600) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (90, 120, 200)).save(buf, "JPEG")
    return buf.getvalue()


class _Content:
    def __init__(self, body: bytes) -> None:
        self._body = body

    async def iter_chunked(self, n: int):
        for i in range(0, len(self._body), n):
            yield self._body[i:i + n]


class _Response:
    def __init__(self, status: int, payload: Any = None, body: bytes = b"", headers: dict | None = None) -> None:
        self.status, self._payload, self.headers = status, payload, headers or {}
        self.content = _Content(body)

    async def json(self, content_type: Any = None) -> Any:
        if self._payload is None:
            raise ValueError("not json")
        return self._payload

    async def __aenter__(self) -> _Response:
        return self

    async def __aexit__(self, *exc: Any) -> bool:
        return False


class FakeSession:
    """Routes by URL prefix. A route is a payload, bytes, an int (HTTP status), or a callable(url, params)."""

    def __init__(self) -> None:
        self.routes: dict[str, Any] = {}
        self.calls: list[str] = []
        self.headers_seen: list[dict] = []

    def get(self, url: str, params: dict | None = None, headers: dict | None = None, timeout: Any = None) -> _Response:
        self.calls.append(url)
        self.headers_seen.append(headers or {})
        for prefix in sorted(self.routes, key=len, reverse=True):
            if url.startswith(prefix):
                v = self.routes[prefix]
                if callable(v):
                    v = v(url, params or {})
                if isinstance(v, _Response):
                    return v
                if isinstance(v, int):
                    return _Response(v)
                if isinstance(v, (bytes, bytearray)):
                    return _Response(200, body=bytes(v))
                return _Response(200, payload=v)
        return _Response(404)

    def count(self, prefix: str) -> int:
        return sum(1 for c in self.calls if c.startswith(prefix))


@pytest.fixture
def net() -> FakeSession:
    return FakeSession()


@pytest.fixture
def museums(net) -> m.Museums:
    return m.Museums(net, version="9.9.9")


def met_object(oid: int, *, public: bool = True, image: bool = True, wikidata: str | None = None) -> dict:
    return {"objectID": oid, "title": f"Work {oid}", "artistDisplayName": "Some Painter", "objectDate": "1889",
            "isPublicDomain": public, "primaryImage": f"https://images.metmuseum.org/{oid}.jpg" if image else "",
            "primaryImageSmall": f"https://images.metmuseum.org/{oid}-small.jpg" if image else "",
            "objectURL": f"https://www.metmuseum.org/art/collection/search/{oid}",
            "objectWikidata_URL": f"https://www.wikidata.org/wiki/{wikidata}" if wikidata else ""}


def cleveland_item(oid: int, *, w: int = 3400, h: int = 2400, licence: str = "CC0") -> dict:
    return {"id": oid, "title": f"Cleveland {oid}", "creation_date": "c. 1870", "share_license_status": licence,
            "url": f"https://clevelandart.org/art/{oid}", "creators": [{"description": "Claude Monet (French, 1840–1926)"}],
            "images": {"web": {"url": f"https://cdn/{oid}_web.jpg", "width": "900", "height": "600"},
                       "print": {"url": f"https://cdn/{oid}_print.jpg", "width": str(w), "height": str(h)}}}


# ------------------------------------------------------------------------------------------- The Met
async def test_every_request_says_who_is_asking(net, museums):
    net.routes[m.CLEVELAND] = {"info": {"total": 0}, "data": []}
    await museums.search("x", sources=["cleveland"])
    ua = net.headers_seen[0]["User-Agent"]
    assert ua.startswith("FrameDeck-HA/9.9.9 (") and "github.com" in ua and "@" in ua


async def test_met_rechecks_public_domain_and_scans_further_to_fill_the_page(net, museums):
    """Seen live: for "monet" the Met's whole first page was not public domain although the filter asked for it."""
    def search(url, params):
        off = int(params["offset"])
        return {"total": 60, "objectIDs": list(range(off + 1, min(60, off + int(params["limit"])) + 1))}
    net.routes[MET_SEARCH] = search
    net.routes[MET_OBJ] = lambda url, params: met_object(int(url.rsplit("/", 1)[1]), public=int(url.rsplit("/", 1)[1]) > 24)
    res = await museums.search("monet", sources=["met"])
    assert res.errors == {} and len(res.items) == 24
    assert [a.id for a in res.items][:3] == ["25", "26", "27"]
    assert res.more["met"] is True
    assert all(a.license.startswith("CC0") and a.source == "met" for a in res.items)


async def test_met_pictures_come_from_wikimedia_commons_first(net, museums):
    """The Met's image server answers apps with a bot-check page at times; Commons has the same open images."""
    net.routes[MET_SEARCH] = {"total": 2, "objectIDs": [1, 2]}
    net.routes[MET_OBJ + "1"] = met_object(1, wikidata="Q111")
    net.routes[MET_OBJ + "2"] = met_object(2)
    net.routes[m.WIKIDATA_SPARQL] = {"results": {"bindings": [{
        "item": {"value": "http://www.wikidata.org/entity/Q111"},
        "img": {"value": "http://commons.wikimedia.org/wiki/Special:FilePath/Wheat%20Field.jpg"}}]}}
    res = await museums.search("", sources=["met"])
    one, two = res.items
    assert one.image_urls == [m.COMMONS_FILE + "Wheat%20Field.jpg?width=3840", "https://images.metmuseum.org/1.jpg"]
    assert one.thumb_url == m.COMMONS_FILE + "Wheat%20Field.jpg?width=640"
    assert two.image_urls == ["https://images.metmuseum.org/2.jpg"]      # no Wikidata entry: the Met's own address


async def test_wikidata_falls_back_to_the_plain_api_when_the_query_service_is_down(net, museums):
    net.routes[MET_SEARCH] = {"total": 1, "objectIDs": [1]}
    net.routes[MET_OBJ + "1"] = met_object(1, wikidata="Q111")
    net.routes[m.WIKIDATA_SPARQL] = 503
    net.routes[m.WIKIDATA_API] = {"entities": {"Q111": {"claims": {"P18": [
        {"mainsnak": {"datavalue": {"value": "Wheat Field with Cypresses.jpg"}}}]}}}}
    res = await museums.search("", sources=["met"])
    assert res.items[0].image_urls[0] == m.COMMONS_FILE + "Wheat_Field_with_Cypresses.jpg?width=3840"


async def test_a_museum_that_refuses_us_is_left_alone_for_a_while(net, museums):
    """Seen live: the Met answers 403 to a client that asks too fast. Asking again at once only prolongs it."""
    net.routes[MET_SEARCH] = _Response(403)
    net.routes[m.CLEVELAND] = {"info": {"total": 1}, "data": [cleveland_item(7)]}
    first = await museums.search("monet", sources=["met", "cleveland"])
    assert "403" in first.errors["met"] and [a.key for a in first.items] == ["cleveland:7"]
    asked = net.count(MET_SEARCH)
    again = await museums.search("degas", sources=["met", "cleveland"])
    assert "slow down" in again.errors["met"] and net.count(MET_SEARCH) == asked     # not contacted again
    assert [a.key for a in again.items] == ["cleveland:7"]                            # the others still answer
    museums._blocked.clear()                                                          # ...and later it is tried again
    net.routes[MET_SEARCH] = {"total": 0, "objectIDs": []}
    assert (await museums.search("degas", sources=["met"])).errors == {}


async def test_met_reports_an_outage_instead_of_an_empty_result(net, museums):
    net.routes[MET_SEARCH] = {"total": 30, "objectIDs": list(range(1, 25))}
    net.routes[MET_OBJ] = 500
    res = await museums.search("monet", sources=["met"])
    assert res.items == [] and "does not answer" in res.errors["met"]


async def test_get_by_key_tells_not_found_from_a_network_failure(net, museums):
    net.routes[MET_OBJ + "5"] = met_object(5, public=False)
    with pytest.raises(m.MuseumError, match="not in the public domain"):
        await museums.get("met:5")
    net.routes[MET_OBJ + "6"] = 500
    with pytest.raises(m.MuseumError, match="HTTP 500"):
        await museums.get("met:6")
    for bad in ("louvre:1", "met:", "met:../etc", "nonsense", ""):
        with pytest.raises(m.MuseumError, match="Unknown artwork"):
            await museums.get(bad)
    net.routes[MET_OBJ + "8"] = met_object(8)
    art = await museums.get("met:8")
    assert art.key == "met:8" and art.label == "Some Painter - Work 8" and art.credit == "Some Painter · 1889 · The Met"
    calls = len(net.calls)
    assert (await museums.get("met:8")) is art and len(net.calls) == calls            # remembered


# ------------------------------------------------------------------------------------------- Cleveland
async def test_cleveland_keeps_cc0_only_and_reads_sizes(net, museums):
    seen = {}

    def route(url, params):
        seen.update(params)
        return {"info": {"total": 2}, "data": [cleveland_item(1), cleveland_item(2, licence="Copyrighted")]}
    net.routes[m.CLEVELAND] = route
    res = await museums.search("monet", sources=["cleveland"], kind="paintings")
    assert [a.key for a in res.items] == ["cleveland:1"] and res.more["cleveland"] is False
    a = res.items[0]
    assert (a.artist, a.width, a.height, a.license) == ("Claude Monet", 3400, 2400, "CC0")
    assert a.image_urls == ["https://cdn/1_print.jpg"] and a.thumb_url == "https://cdn/1_web.jpg"
    assert seen["cc0"] == 1 and seen["has_image"] == 1 and seen["type"] == "Painting" and seen["q"] == "monet"
    seen.clear()
    await museums.search("", sources=["cleveland"], kind="all")
    assert "type" not in seen and "q" not in seen                        # browsing everything: no filter sent


async def test_cleveland_get_by_key(net):
    net.routes[m.CLEVELAND + "135382"] = {"data": cleveland_item(135382)}
    art = await m.Museums(net).get("cleveland:135382")
    assert art.title == "Cleveland 135382" and art.museum == "Cleveland Museum of Art"


# ------------------------------------------------------------------------------------------- Rijksmuseum
def rijks_routes(net: FakeSession, ident: str, *, public: bool = True) -> None:
    base = f"https://id.rijksmuseum.nl/{ident}"
    net.routes[base] = {
        "identified_by": [{"content": "Het melkmeisje", "language": [{"id": "http://vocab.getty.edu/aat/300388256"}]},
                          {"content": "The Milkmaid", "language": [{"id": "http://vocab.getty.edu/aat/300388277"}]}],
        "produced_by": {"part": [{"carried_out_by": [{"notation": [{"@language": "en", "@value": "Johannes Vermeer"}]}]}],
                        "timespan": {"identified_by": [{"content": "c. 1660"}]}},
        "shows": [{"id": f"https://id.rijksmuseum.nl/vi-{ident}"}],
        "subject_of": [{"digitally_carried_by": [{"access_point": [{"id": f"https://www.rijksmuseum.nl/en/collection/{ident}"}]}]}],
    }
    licence = "https://creativecommons.org/publicdomain/zero/1.0/" if public else "https://rightsstatements.org/InC"
    net.routes[f"https://id.rijksmuseum.nl/vi-{ident}"] = {
        "subject_to": [{"classified_as": [{"id": licence}]}],
        "digitally_shown_by": [{"id": f"https://id.rijksmuseum.nl/do-{ident}"}]}
    net.routes[f"https://id.rijksmuseum.nl/do-{ident}"] = {
        "access_point": [{"id": f"https://iiif.micr.io/IMG{ident}/full/max/0/default.jpg"}]}


async def test_rijks_follows_the_three_linked_records_and_keeps_only_public_domain(net, museums):
    rijks_routes(net, "100")
    rijks_routes(net, "200", public=False)
    net.routes[m.RIJKS_SEARCH] = lambda url, params: {"orderedItems": (
        [{"id": "https://id.rijksmuseum.nl/100"}, {"id": "https://id.rijksmuseum.nl/200"}] if "title" in params else
        [{"id": "https://id.rijksmuseum.nl/100"}])}
    res = await museums.search("melkmeisje", sources=["rijks"])
    assert [a.key for a in res.items] == ["rijks:100"]                   # listed once, the protected one dropped
    a = res.items[0]
    assert (a.title, a.artist, a.date) == ("The Milkmaid", "Johannes Vermeer", "c. 1660")
    assert a.image_urls == ["https://iiif.micr.io/IMG100/full/!3840,3840/0/default.jpg"]
    assert a.page_url.endswith("/collection/100")
    assert net.headers_seen[-1].get("Accept") == "application/ld+json"
    assert (await m.Museums(net).get("rijks:100")).title == "The Milkmaid"


async def test_rijks_browse_follows_page_tokens_and_does_not_refetch(net, museums):
    for i in range(1, 61):
        rijks_routes(net, str(i))
    pages = {None: (range(1, 31), "t2"), "t2": (range(31, 61), None)}

    def route(url, params):
        token = url.split("pageToken=")[1] if "pageToken=" in url else None
        ids, nxt = pages[token]
        d = {"orderedItems": [{"id": f"https://id.rijksmuseum.nl/{i}"} for i in ids]}
        if nxt:
            d["next"] = {"id": f"{m.RIJKS_SEARCH}?pageToken={nxt}"}
        return d
    net.routes[m.RIJKS_SEARCH] = route
    first = await museums.search("", sources=["rijks"])
    assert len(first.items) == 24 and first.more["rijks"] is True and net.count(m.RIJKS_SEARCH) == 1
    second = await museums.search("", sources=["rijks"], page=1)
    assert [a.id for a in second.items][:2] == ["25", "26"] and net.count(m.RIJKS_SEARCH) == 2
    third = await museums.search("", sources=["rijks"], page=2)
    assert len(third.items) == 12 and third.more["rijks"] is False and net.count(m.RIJKS_SEARCH) == 2


# ------------------------------------------------------------------------------------------- together
async def test_one_museum_down_does_not_hide_the_others_and_results_are_interleaved(net, museums):
    net.routes[MET_SEARCH] = 500
    net.routes[m.CLEVELAND] = {"info": {"total": 2}, "data": [cleveland_item(1), cleveland_item(2)]}
    rijks_routes(net, "100")
    net.routes[m.RIJKS_SEARCH] = {"orderedItems": [{"id": "https://id.rijksmuseum.nl/100"}]}
    res = await museums.search("x")
    assert set(res.errors) == {"met"} and "500" in res.errors["met"]
    assert [a.key for a in res.items] == ["cleveland:1", "rijks:100", "cleveland:2"]
    assert (await museums.search("x", sources=["nowhere"])).items                    # unknown names mean "all"


async def test_pick_is_repeatable_for_a_seed_and_honours_orientation(net, museums):
    def route(url, params):
        skip, limit = int(params["skip"]), int(params["limit"])
        data = [cleveland_item(i, w=2400 if i % 2 else 3400, h=3400 if i % 2 else 2400) for i in range(skip, skip + limit)]
        return {"info": {"total": 500}, "data": data}
    net.routes[m.CLEVELAND] = route
    seed = m.seed_for("2026-11-26", "living room")
    a = await museums.pick("", sources=["cleveland"], seed=seed)
    b = await m.Museums(net).pick("", sources=["cleveland"], seed=seed)
    c = await museums.pick("", sources=["cleveland"], seed=m.seed_for("2026-11-27", "living room"))
    assert a.key == b.key and a.key != c.key                                          # same day same work, next day another
    for s in range(6):
        wide = await museums.pick("", sources=["cleveland"], seed=s, orientation="landscape")
        tall = await museums.pick("", sources=["cleveland"], seed=s, orientation="portrait")
        assert wide.width > wide.height and tall.height > tall.width
    assert m.seed_for("a", 1) == m.seed_for("a", 1) != m.seed_for("a", 2)


async def test_pick_moves_on_when_a_museum_is_down_or_empty(net, museums):
    net.routes[MET_SEARCH] = 500
    net.routes[m.RIJKS_SEARCH] = {"orderedItems": []}
    net.routes[m.CLEVELAND] = lambda url, params: {"info": {"total": 1}, "data": [cleveland_item(9)]}
    for seed in range(5):                                        # whatever order the seed shuffles the museums into
        assert (await museums.pick("", seed=seed)).key == "cleveland:9"
    net.routes[m.CLEVELAND] = 500
    assert await m.Museums(net).pick("", seed=1) is None


# ------------------------------------------------------------------------------------------- download
async def test_download_tries_the_next_address_when_one_sends_a_web_page(net, museums):
    art = m.Artwork("met", "1", image_urls=["https://commons/a.jpg", "https://images.metmuseum.org/1.jpg"])
    net.routes["https://commons/a.jpg"] = b"<html>Please verify you are human</html>"
    net.routes["https://images.metmuseum.org/1.jpg"] = jpeg()
    data = await museums.download(art)
    assert Image.open(io.BytesIO(data)).size == (800, 600)
    net.routes["https://images.metmuseum.org/1.jpg"] = b"<html>nope</html>"
    with pytest.raises(m.MuseumError, match="web page instead of the picture"):
        await museums.download(art)
    net.routes["https://commons/a.jpg"] = 404
    net.routes["https://images.metmuseum.org/1.jpg"] = 404
    with pytest.raises(m.MuseumError, match="HTTP 404"):
        await museums.download(art)
    with pytest.raises(m.MuseumError, match="no image"):
        await museums.download(m.Artwork("met", "2"))


async def test_download_refuses_a_file_that_is_too_large(net, museums, monkeypatch):
    monkeypatch.setattr(m, "MAX_DOWNLOAD", 1000)
    net.routes["https://cdn/huge.jpg"] = b"\xff" * 5000
    with pytest.raises(m.MuseumError, match="too large"):
        await museums.download(m.Artwork("cleveland", "1", image_urls=["https://cdn/huge.jpg"]))
