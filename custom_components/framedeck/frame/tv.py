"""What FrameDeck asks a Samsung The Frame TV, and how it copes with the answers.

Every operation opens its own short conversation with the TV and closes it: Frame firmwares differ a lot, some
never acknowledge a command, and a connection left half-open blocks the next one. One operation at a time per TV.

Nothing here imports Home Assistant.
"""
from __future__ import annotations

import asyncio
import html
import json
import random
import socket
import ssl
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import aiohttp

from .protocol import (
    ArtChannel,
    ConnInfo,
    D2DSocket,
    FrameError,
    Gone,
    NotAFrame,
    ProtocolError,
    Timeout,
    TVRefused,
    Unauthorized,
    Unreachable,
    as_bool,
    as_int,
    as_str,
    json_object,
    no_verify_context,
    remote_key,
)

CATEGORY_MINE = "MY-C0002"
CATEGORY_FAVOURITES = "MY-C0004"
CATEGORY_STORE = "MY-C0008"

DEFAULT_MATTE_TYPES = ["none", "modernthin", "modern", "modernwide", "flexible", "shadowbox", "panoramic",
                       "triptych", "mix", "squares"]
DEFAULT_MATTE_COLORS = ["black", "neutral", "antique", "warm", "polar", "sand", "seafoam", "sage", "burgundy",
                        "navy", "apricot", "byzantine", "lavender", "redorange", "skyblue", "turquoise"]

Log = Callable[[str], None]


@dataclass(slots=True)
class TVInfo:
    host: str
    name: str
    model: str | None
    mac: str | None
    frame: bool
    resolution: str | None
    power: str | None
    port: int
    device_id: str | None = None
    firmware: str | None = None

    @property
    def is_on(self) -> bool:
        """Newer Frames keep answering in standby and say so; older ones simply stop answering."""
        return (self.power or "on").lower() == "on"


@dataclass(slots=True)
class Artwork:
    content_id: str
    category_id: str | None = None
    matte_id: str | None = None
    portrait_matte_id: str | None = None
    width: int | None = None
    height: int | None = None
    image_date: str | None = None
    favorite: bool = False


@dataclass(slots=True)
class Library:
    mine: list[Artwork] = field(default_factory=list)
    store_count: int = 0
    current: str | None = None
    art_mode: bool | None = None

    def get(self, content_id: str | None) -> Artwork | None:
        return next((a for a in self.mine if a.content_id == content_id), None)


@dataclass(slots=True)
class Rotation:
    enabled: bool = False
    minutes: int = 0
    shuffle: bool = True
    category_id: str = CATEGORY_MINE
    known: bool = False


@dataclass(slots=True)
class ShowResult:
    shown: bool
    current: str | None
    category_used: str | None = None


def _new_id() -> str:
    return str(uuid.uuid4())


def _conn_request(rid: str) -> dict:
    return {"d2d_mode": "socket", "connection_id": random.randrange(4 * 1024 * 1024 * 1024), "id": rid}


def normalise_rotation(d: dict | None) -> Rotation:
    """Both the ``auto_rotation`` and the ``slideshow`` answers, in one shape."""
    if not isinstance(d, dict) or "value" not in d:
        return Rotation()
    value = as_str(d.get("value")) or "off"
    minutes = int(value) if value.isdigit() else 0
    return Rotation(enabled=minutes > 0, minutes=minutes,
                    shuffle="shuffle" in (as_str(d.get("type")) or "shuffleslideshow"),
                    category_id=as_str(d.get("category_id")) or CATEGORY_MINE, known=True)


async def probe(session: aiohttp.ClientSession, host: str, *, ports: tuple[int, ...] = (8001, 8002),
                timeout: float = 2.0, ssl_context: ssl.SSLContext | None = None,
                tls_ports: tuple[int, ...] = (8002,)) -> TVInfo | None:
    """Ask a host for its Samsung REST descriptor. ``None`` when nothing Samsung-like answers.

    A real TV serves it in plain http on 8001 and in https on 8002.
    """
    for port in ports:
        secure = port in tls_ports
        url = f"{'https' if secure else 'http'}://{host}:{port}/api/v2/"
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout),
                                   ssl=(ssl_context or no_verify_context()) if secure else None) as r:
                d = json_object(await r.text())
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError):
            continue
        dev = d.get("device") if d else None
        if not isinstance(dev, dict) or not dev:
            continue
        token_auth = as_str(dev.get("TokenAuthSupport")) == "true"
        name = as_str(d.get("name")) or as_str(dev.get("name")) or host
        return TVInfo(
            host=host, name=html.unescape(name).strip(),
            model=as_str(dev.get("modelName")) or as_str(d.get("model")),
            mac=as_str(dev.get("wifiMac")), frame=as_bool(dev.get("FrameTVSupport")),
            resolution=as_str(dev.get("resolution")), power=as_str(dev.get("PowerState")),
            port=8002 if (token_auth or secure) else port,
            device_id=as_str(dev.get("duid")) or as_str(dev.get("id")) or as_str(d.get("id")),
            firmware=as_str(dev.get("firmwareVersion")),
        )
    return None


def wake_on_lan(mac: str, broadcast: str = "255.255.255.255") -> None:
    """Send the magic packet (blocking, a few datagrams). A Frame in deep standby only listens to this."""
    raw = bytes.fromhex(mac.replace(":", "").replace("-", ""))
    if len(raw) != 6:
        raise ValueError("invalid MAC address")
    packet = b"\xff" * 6 + raw * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for _ in range(3):
            s.sendto(packet, (broadcast, 9))
            s.sendto(packet, (broadcast, 7))


class FrameTV:
    """One Frame TV."""

    def __init__(self, session: aiohttp.ClientSession, host: str, port: int = 8002, *,
                 client_name: str = "FrameDeck HA", token: str | None = None,
                 on_token: Callable[[str], None] | None = None, ssl_context: ssl.SSLContext | None = None,
                 use_tls: bool | None = None, log: Log | None = None) -> None:
        self.session = session
        self.host, self.port = host, port
        self.client_name = client_name
        self.token = token
        self._on_token = on_token
        self._ssl = ssl_context or no_verify_context()
        self._use_tls = use_tls
        self._log = log or (lambda _m: None)
        self._lock = asyncio.Lock()
        # Tunables (the tests shorten them)
        self.timeout = 15.0
        self.pair_timeout = 60.0
        self.upload_timeout = 90.0
        self.op_deadline = 60.0
        self.rotation_timeout = 6.0
        self.art_mode_settle = 3.0
        self.verify_tries = 4
        self.verify_delay = 1.5
        self.lock_wait = 45.0

    @property
    def tls(self) -> bool:
        return self._use_tls if self._use_tls is not None else self.port == 8002

    @property
    def is_paired(self) -> bool:
        return bool(self.token)

    def _set_token(self, token: str | None) -> None:
        if token and token != self.token:
            self.token = token
            if self._on_token:
                self._on_token(token)

    def channel(self) -> ArtChannel:
        return ArtChannel(self.session, self.host, self.port, self.tls, self.client_name, self.token,
                          ssl_context=self._ssl, log=self._log)

    @asynccontextmanager
    async def art(self, *, open_timeout: float | None = None, deadline: float | None = None) -> AsyncIterator[ArtChannel]:
        """Open the Art channel for one operation. Bounded twice: waiting for the TV to be free, and the whole
        operation (a TV that keeps the socket open but never sends the expected answer would block forever)."""
        try:
            await asyncio.wait_for(self._lock.acquire(), timeout=self.lock_wait)
        except asyncio.TimeoutError as e:
            raise FrameError("The TV is still busy with another operation. Wait a few seconds and retry.") from e
        ch: ArtChannel | None = None
        try:
            attempt = 0
            while True:
                had_token = bool(self.token)
                ch = self.channel()
                try:
                    await ch.open(open_timeout or self.timeout)
                    break
                except Unauthorized:
                    # A TV that is waking up can refuse a perfectly good token once.
                    if attempt >= 1 or not had_token:
                        raise
                    attempt += 1
                    self._log("TV refused the connection with a token; trying once more")
                    await asyncio.sleep(1.5)
            self._set_token(ch.token)
            try:
                async with asyncio.timeout(deadline or self.op_deadline):
                    yield ch
            except TimeoutError as e:
                raise Timeout("operation") from e
        finally:
            if ch is not None:
                await ch.close()
            self._lock.release()

    # ------------------------------------------------------------------------------------------ pairing
    async def info(self, timeout: float = 3.0) -> TVInfo | None:
        ports = (self.port,) + tuple(p for p in (8001, 8002) if p != self.port)
        return await probe(self.session, self.host, ports=ports, timeout=timeout, ssl_context=self._ssl,
                           tls_ports=(8002, self.port) if self.tls else (8002,))

    async def pair(self) -> str:
        """First connection: the TV shows a request to accept. Returns the Art API version; the token is kept."""
        async with self.art(open_timeout=self.pair_timeout, deadline=self.pair_timeout + self.timeout) as ch:
            version = await self._api_version(ch)
        self._log(f"paired; token stored: {bool(self.token)}")
        return version

    async def _api_version(self, ch: ArtChannel) -> str:
        try:
            d = await ch.request({"request": "api_version"}, timeout=self.timeout)
        except TVRefused:
            d = await ch.request({"request": "get_api_version"}, timeout=self.timeout)  # older firmwares
        version = as_str(d.get("version"))
        if not version:
            raise ProtocolError("missing version")
        return version

    async def api_version(self) -> str:
        async with self.art() as ch:
            return await self._api_version(ch)

    # ------------------------------------------------------------------------------------------ library
    async def _content_list(self, ch: ArtChannel) -> list[dict]:
        d = await ch.request({"request": "get_content_list", "category": None}, timeout=self.timeout)
        raw = d.get("content_list")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError as e:
                raise ProtocolError("unreadable content_list") from e
        if not isinstance(raw, list):
            raise ProtocolError("missing content_list")
        return [it for it in raw if isinstance(it, dict)]

    async def _art_mode(self, ch: ArtChannel) -> bool | None:
        try:
            d = await ch.request({"request": "get_artmode_status"}, timeout=self.timeout)
        except FrameError:
            return None
        value = as_str(d.get("value"))
        return None if value is None else value.lower() == "on"

    async def _current(self, ch: ArtChannel) -> str | None:
        try:
            d = await ch.request({"request": "get_current_artwork"}, timeout=self.timeout)
        except FrameError:
            return None
        return as_str(d.get("content_id"))

    async def library(self) -> Library:
        """The pictures stored on the TV (the user's own, not the Art Store), what is on screen, and Art Mode."""
        async with self.art() as ch:
            items = await self._content_list(ch)
            current = await self._current(ch)
            mode = await self._art_mode(ch)
        return self._library_from(items, current, mode)

    @staticmethod
    def _library_from(items: list[dict], current: str | None, mode: bool | None) -> Library:
        mine: list[Artwork] = []
        index: dict[str, Artwork] = {}
        other: set[str] = set()
        for it in items:
            cid = as_str(it.get("content_id"))
            if not cid:
                continue
            cat = as_str(it.get("category_id"))
            fav = as_bool(it.get("favorite")) or cat == CATEGORY_FAVOURITES
            if cid in index:  # the TV can list one picture under several categories (favourites)
                index[cid].favorite = index[cid].favorite or fav
                continue
            if not (cid.startswith("MY_F") or cat == CATEGORY_MINE):
                other.add(cid)
                continue
            art = Artwork(content_id=cid, category_id=cat, matte_id=as_str(it.get("matte_id")),
                          portrait_matte_id=as_str(it.get("portrait_matte_id")), width=as_int(it.get("width")),
                          height=as_int(it.get("height")), image_date=as_str(it.get("image_date")), favorite=fav)
            index[cid] = art
            mine.append(art)
        return Library(mine=mine, store_count=len(other), current=current, art_mode=mode)

    async def status(self) -> tuple[bool | None, str | None]:
        """(Art Mode, picture on screen) in one short conversation: the cheap poll."""
        async with self.art(deadline=20) as ch:
            return await self._art_mode(ch), await self._current(ch)

    # ------------------------------------------------------------------------------------------ thumbnails
    async def thumbnails(self, ids: list[str], *, batch: int = 8,
                         progress: Callable[[dict[str, bytes]], Awaitable[None] | None] | None = None) -> dict[str, bytes]:
        """{content_id: image bytes}. In short batches, each on its own connection, so that other operations
        can slot in between. Some 2020-2021 Frames refuse the batched request: they are asked one by one."""
        out: dict[str, bytes] = {}
        batch_refused = False
        for start in range(0, len(ids), batch):
            part = ids[start:start + batch]
            got: dict[str, bytes] = {}
            if not batch_refused:
                try:
                    async with self.art(deadline=40) as ch:
                        got = await self._thumbnail_list(ch, part)
                except TVRefused as e:
                    self._log(f"thumbnail batch refused ({e}); asking one by one")
                    batch_refused = True
                except FrameError as e:
                    self._log(f"thumbnail batch failed: {e}")
                    break
            if batch_refused:
                answered = 0
                for cid in part:
                    try:
                        async with self.art(deadline=40) as ch:
                            data = await self._thumbnail_one(ch, cid)
                        if data:
                            got[cid] = data
                        answered += 1
                    except FrameError as e:
                        self._log(f"single thumbnail for {cid} failed: {e}")
                if answered == 0:
                    self._log("the TV answers no thumbnail request; stopping")
                    break
            out.update(got)
            if progress and got:
                r = progress(got)
                if asyncio.iscoroutine(r):
                    await r
        return out

    async def _thumbnail_list(self, ch: ArtChannel, ids: list[str]) -> dict[str, bytes]:
        rid = _new_id()
        p = await ch.request({"request": "get_thumbnail_list", "content_id_list": [{"content_id": c} for c in ids],
                              "conn_info": _conn_request(rid)}, request_id=rid, timeout=20)
        sock = D2DSocket(ConnInfo(p, self.host), self._ssl)
        out: dict[str, bytes] = {}
        try:
            await sock.connect()
            total, current = 1, -1
            while current + 1 < total:
                header, data = await sock.receive_file()
                n = as_int(header.get("num"))
                current = n if n is not None else current + 1
                total = as_int(header.get("total")) or total
                fid = as_str(header.get("fileID"))
                if fid and data:
                    out[fid] = data
                elif fid:
                    self._log(f"TV sent an empty thumbnail for {fid}")
        finally:
            await sock.close()
        return out

    async def _thumbnail_one(self, ch: ArtChannel, cid: str) -> bytes | None:
        rid = _new_id()
        p = await ch.request({"request": "get_thumbnail", "content_id": cid, "conn_info": _conn_request(rid)},
                             request_id=rid, timeout=20)
        inline = p.get("binary")
        if isinstance(inline, (bytes, bytearray)) and inline:
            return bytes(inline)  # Art API 0.97 sends the picture in the answer itself
        sock = D2DSocket(ConnInfo(p, self.host), self._ssl)
        try:
            await sock.connect()
            _, data = await sock.receive_file()
        finally:
            await sock.close()
        return data or None

    # ------------------------------------------------------------------------------------------ upload
    async def upload(self, data: bytes, *, file_type: str = "jpg", matte: str = "none",
                     portrait_matte: str | None = None, show: bool = False) -> str:
        """Send a picture; returns the id the TV gave it. ``show`` also puts it on screen (not verified here:
        use :meth:`show` when the confirmation matters)."""
        async with self.art(deadline=self.upload_timeout * 2 + 30) as ch:
            try:
                cid = await self._upload(ch, data, file_type, matte, portrait_matte)
            except TVRefused as e:
                self._log(f"upload refused ({e}); trying once more")
                await asyncio.sleep(1.5)
                cid = await self._upload(ch, data, file_type, matte, portrait_matte)
            if show:
                try:
                    await ch.request({"request": "select_image", "category_id": CATEGORY_MINE, "content_id": cid,
                                      "show": True}, timeout=self.timeout)
                except FrameError as e:
                    self._log(f"select_image after upload failed: {e}")
            return cid

    async def _upload(self, ch: ArtChannel, data: bytes, file_type: str, matte: str, portrait_matte: str | None) -> str:
        ft = file_type.lower()
        if ft == "jpeg":
            ft = "jpg"
        matte = matte or "none"
        portrait = portrait_matte or matte
        uid = _new_id()
        deadline = time.monotonic() + self.upload_timeout
        try:
            version = await self._api_version(ch)
        except FrameError:
            version = None
        if version == "0.97":
            # Old Art API: one binary websocket message = uint16-be header length + header JSON + picture.
            inner = {"request": "send_image", "file_type": "JPEG" if ft == "jpg" else ft.upper(),
                     "matte_id": matte, "id": uid}
            outer = {"method": "ms.channel.emit",
                     "params": {"data": json.dumps(inner), "to": "host", "event": "art_app_request"}}
            header = json.dumps(outer, separators=(",", ":")).encode()
            if len(header) > 0xFFFF:
                raise ProtocolError("upload header too large")
            await ch.send_binary(len(header).to_bytes(2, "big") + header + data)
            done = await ch.wait_d2d(uid, "image_added", deadline, "send_image")
            cid = as_str(done.get("content_id"))
            if not cid:
                raise ProtocolError("no content_id after the upload")
            return cid
        ready = await ch.request({
            "request": "send_image", "file_type": ft, "file_size": len(data),
            "image_date": datetime.now().strftime("%Y:%m:%d %H:%M:%S"),
            "matte_id": matte, "portrait_matte_id": portrait, "conn_info": _conn_request(uid),
        }, wait_sub="ready_to_use", request_id=uid, timeout=self.upload_timeout)
        info = ConnInfo(ready, self.host)
        self._log(f"upload: {len(data)} bytes ({ft}), transfer socket {info.ip}:{info.port}"
                  + (" (encrypted)" if info.secured else ""))
        started = time.monotonic()
        sock = D2DSocket(info, self._ssl)
        try:
            await sock.connect()
            await sock.send_file({"num": 0, "total": 1, "fileLength": len(data), "fileName": "image",
                                  "fileType": ft, "secKey": info.key or "", "version": "0.0.1"}, data)
            self._log(f"upload: handed to the TV in {time.monotonic() - started:.1f} s, waiting for its confirmation")
            # The transfer socket stays open until the TV confirms: closing it at once can drop the tail of the file.
            done = await ch.wait_d2d(None, "image_added", deadline, "send_image")
        finally:
            await sock.close()
        cid = as_str(done.get("content_id"))
        if not cid:
            raise ProtocolError("no content_id after the upload")
        self._log(f"upload: confirmed by the TV as {cid} after {time.monotonic() - started:.1f} s")
        return cid

    # ------------------------------------------------------------------------------------------ show
    async def show(self, content_id: str) -> ShowResult:
        """Put a picture on screen and CONFIRM it by asking the TV what it displays.

        A TV can refuse one form of the command (error -7 seen on a 2024 Frame) and accept another, so three
        are tried: the picture's own category, no category, then "My pictures". Each attempt is verified.
        """
        async with self.art(deadline=90) as ch:
            item = next((it for it in await self._content_list(ch) if as_str(it.get("content_id")) == content_id), None)
            if item is None:
                raise Gone()
            category = as_str(item.get("category_id"))
            if await self._art_mode(ch) is False:
                try:
                    await ch.request({"request": "set_artmode_status", "value": "on"}, timeout=self.timeout)
                    await asyncio.sleep(self.art_mode_settle)
                except FrameError as e:
                    self._log(f"could not switch Art Mode on first ({e}); continuing")
            variants: list[str | None] = []
            for v in (category, None, CATEGORY_MINE):
                if v not in variants:
                    variants.append(v)
            errors: list[str] = []
            current: str | None = None
            for v in variants:
                try:
                    await ch.request({"request": "select_image", "category_id": v, "content_id": content_id,
                                      "show": True}, timeout=self.timeout)
                except TVRefused as e:
                    errors.append(f"category={v}: error {e.error_code}")
                    self._log(f"select_image refused with category={v}")
                    continue
                for _ in range(self.verify_tries):
                    current = await self._current(ch)
                    if current == content_id:
                        return ShowResult(True, current, v)
                    await asyncio.sleep(self.verify_delay)
            if len(errors) == len(variants):
                raise TVRefused("select_image", "; ".join(errors))
            return ShowResult(False, current, None)

    # ------------------------------------------------------------------------------------------ changes
    async def delete(self, ids: list[str]) -> tuple[list[str], list[str]]:
        """(deleted, still there): checked against the TV's own list instead of trusting the answer."""
        async with self.art() as ch:
            for start in range(0, len(ids), 20):
                part = ids[start:start + 20]
                await ch.request({"request": "delete_image_list",
                                  "content_id_list": [{"content_id": c} for c in part]}, timeout=self.timeout)
        async with self.art() as ch:
            left = {as_str(it.get("content_id")) for it in await self._content_list(ch)}
        return [c for c in ids if c not in left], [c for c in ids if c in left]

    async def set_favourite(self, content_id: str, on: bool) -> None:
        async with self.art() as ch:
            await ch.request({"request": "change_favorite", "content_id": content_id,
                              "status": "on" if on else "off"}, wait_sub="favorite_changed", timeout=self.timeout)

    async def matte_options(self) -> tuple[list[str], list[str]]:
        """(types, colours) this TV offers. A matte id is ``type_colour``, or ``none``."""
        d: dict = {}
        try:
            async with self.art() as ch:
                d = await ch.request({"request": "get_matte_list"}, timeout=self.timeout)
        except FrameError as e:
            self._log(f"matte list unavailable: {e}")

        def names(raw: Any, key: str) -> list[str]:
            if isinstance(raw, str):
                try:
                    raw = json.loads(raw)
                except ValueError:
                    return []
            if not isinstance(raw, list):
                return []
            return [n for n in ((as_str(x.get(key)) if isinstance(x, dict) else as_str(x)) for x in raw) if n]

        types = names(d.get("matte_type_list") or d.get("matte_list"), "matte_type") or list(DEFAULT_MATTE_TYPES)
        colours = names(d.get("matte_color_list"), "color") or list(DEFAULT_MATTE_COLORS)
        if "none" not in types:
            types.insert(0, "none")
        return types, colours

    async def change_matte(self, ids: list[str], matte: str, portrait_matte: str | None = None) -> tuple[list[str], dict[str, str]]:
        """Change the matte, then read back what the TV kept: (changed, {id: why not}).

        An upload sets both the landscape and the portrait matte; changing only one leaves the pair inconsistent
        and the TV answers error -7. So both are sent, then the other accepted forms. A TV also refuses for the
        picture on screen and for pictures another device sent: those come back in the second value.
        """
        m = matte or "none"
        p = portrait_matte or m
        forms: list[dict] = [{"matte_id": m, "portrait_matte_id": p}, {"matte_id": m}]
        if m == "none":
            forms.append({"matte_id": "none", "portrait_matte_id": "none"})
        refused: dict[str, str] = {}
        async with self.art() as ch:
            for cid in ids:
                last: str | None = None
                for form in forms:
                    try:
                        await ch.request({"request": "change_matte", "content_id": cid, **form}, timeout=self.timeout)
                        last = None
                        break
                    except TVRefused as e:
                        last = f"error {e.error_code}"
                if last:
                    refused[cid] = last
        async with self.art() as ch:
            now = {as_str(it.get("content_id")): as_str(it.get("matte_id")) for it in await self._content_list(ch)}
        changed = [c for c in ids if now.get(c) == m]
        for c in ids:
            if c not in changed and c not in refused:
                refused[c] = f"the TV kept {now.get(c) or 'its matte'}"
        for c in changed:
            refused.pop(c, None)
        return changed, refused

    # ------------------------------------------------------------------------------------------ settings
    async def set_art_mode(self, on: bool) -> None:
        async with self.art() as ch:
            await ch.request({"request": "set_artmode_status", "value": "on" if on else "off"}, timeout=self.timeout)

    async def artmode_settings(self) -> dict[str, Any]:
        """Every Art Mode setting the TV reports, as {item: value} (brightness, colour temperature, sensors...)."""
        async with self.art() as ch:
            return await self._artmode_settings(ch)

    async def _artmode_settings(self, ch: ArtChannel) -> dict[str, Any]:
        try:
            d = await ch.request({"request": "get_artmode_settings"}, timeout=self.timeout)
        except FrameError:
            return {}
        raw = d.get("data")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                return {}
        if not isinstance(raw, list):
            return {}
        return {str(it["item"]): it.get("value") for it in raw if isinstance(it, dict) and it.get("item")}

    async def brightness(self) -> int | None:
        async with self.art() as ch:
            return await self._brightness(ch)

    async def _brightness(self, ch: ArtChannel) -> int | None:
        value = as_int((await self._artmode_settings(ch)).get("brightness"))
        if value is not None:
            return value
        try:
            d = await ch.request({"request": "get_brightness"}, timeout=self.timeout)
        except FrameError:
            return None
        return as_int(d.get("value"))

    async def set_brightness(self, value: int) -> None:
        async with self.art() as ch:
            await ch.request({"request": "set_brightness", "value": max(1, min(10, int(value)))}, timeout=self.timeout)

    async def set_color_temperature(self, value: int) -> None:
        """Colour tone of Art Mode, on the Frame's own scale: -5 (warm) ... +5 (cool), like the Samsung apps."""
        async with self.art() as ch:
            await ch.request({"request": "set_color_temperature", "value": max(-5, min(5, int(value)))}, timeout=self.timeout)

    async def read_rotation(self) -> Rotation:
        """Read on its own short connections: a TV that stays silent on one read would otherwise spoil the rest."""
        for reader in ("get_slideshow_status", "get_auto_rotation_status"):
            try:
                async with self.art(open_timeout=self.rotation_timeout, deadline=self.rotation_timeout + 4) as ch:
                    d = await ch.request({"request": reader}, timeout=self.rotation_timeout)
                if "value" in d:
                    return normalise_rotation(d)
            except (TVRefused, Timeout) as e:
                self._log(f"rotation read {reader}: {e.code}")
        self._log("rotation state unavailable: this TV answers neither read command")
        return Rotation()

    async def set_rotation(self, minutes: int, shuffle: bool, category_id: str = CATEGORY_MINE) -> tuple[Rotation, bool]:
        """Apply the automatic rotation; returns (setting, confirmed by reading it back).

        Newer Frames use ``set_slideshow_status``, older ones ``set_auto_rotation_status``, and some firmwares
        apply the setting without ever answering. So: each command with a short deadline on its own connection;
        if neither answers, both are sent without waiting. Then the setting is read back when the TV allows it.
        """
        value = str(minutes) if minutes > 0 else "off"
        kind = "shuffleslideshow" if shuffle else "slideshow"
        commands = ("set_slideshow_status", "set_auto_rotation_status")
        answered = False
        for req in commands:
            try:
                async with self.art(open_timeout=10, deadline=self.rotation_timeout + 6) as ch:
                    await ch.request({"request": req, "value": value, "category_id": category_id, "type": kind},
                                     timeout=self.rotation_timeout)
                answered = True
                break
            except (TVRefused, Timeout) as e:
                self._log(f"{req}: {e.code}")
        if not answered:
            self._log("no rotation command was acknowledged; sending both without waiting")
            async with self.art(open_timeout=10, deadline=12) as ch:
                for req in commands:
                    rid = _new_id()
                    await ch.emit({"request": req, "value": value, "category_id": category_id, "type": kind,
                                   "id": rid, "request_id": rid})
                await asyncio.sleep(1.0)  # let the frames leave before closing
        now = await self.read_rotation()
        if now.known and now.enabled == (minutes > 0) and now.minutes == max(0, minutes):
            return now, True
        return Rotation(enabled=minutes > 0, minutes=max(0, minutes), shuffle=shuffle, category_id=category_id,
                        known=False), False

    # ------------------------------------------------------------------------------------------ power
    async def press_key(self, key: str, hold: float = 0.0) -> None:
        """A key of the remote, over the TV's remote-control channel (not the Art channel)."""
        async with self._lock:
            token = await remote_key(self.session, self.host, self.port, self.tls, self.client_name, self.token,
                                     key, hold, ssl_context=self._ssl)
        self._set_token(token)

    async def screen_off(self) -> None:
        """Hold the power key: a Frame then switches its screen off instead of toggling Art Mode."""
        await self.press_key("KEY_POWER", hold=3.0)


__all__ = [
    "Artwork", "FrameError", "FrameTV", "Gone", "Library", "NotAFrame", "ProtocolError", "Rotation", "ShowResult",
    "TVInfo", "TVRefused", "Timeout", "Unauthorized", "Unreachable", "normalise_rotation", "probe", "wake_on_lan",
]
