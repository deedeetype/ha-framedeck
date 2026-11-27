"""Samsung The Frame "Art" channel, spoken over asyncio.

Two connections are involved:

* a websocket (``wss://tv:8002/api/v2/channels/com.samsung.art-app``) that carries JSON requests and answers;
* a short-lived TCP or TLS socket the TV opens on demand for file transfers (pictures going up, thumbnails
  coming down). Samsung calls it the "d2d" socket.

This module knows the wire format only. What to ask the TV, and in which order, lives in ``tv.py``.
Nothing here imports Home Assistant.
"""
from __future__ import annotations

import asyncio
import base64
import json
import ssl
import time
import uuid
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

import aiohttp

ART_ENDPOINT = "com.samsung.art-app"
REMOTE_ENDPOINT = "samsung.remote.control"
MAX_WS_MESSAGE = 64 * 1024 * 1024
MAX_HEADER = 1 << 20

Log = Callable[[str], None]


class FrameError(Exception):
    """Base class. ``code`` is stable and safe to use as a translation key."""

    code = "unknown"


class Unauthorized(FrameError):
    """The TV refused the connection: pairing declined, or this device was removed on the TV."""

    code = "unauthorized"

    def __init__(self) -> None:
        super().__init__("The TV refused the connection. Accept the request on the TV screen, then try again.")


class Timeout(FrameError):
    """Nothing (or not the expected answer) arrived in time."""

    code = "timeout"

    def __init__(self, what: str) -> None:
        super().__init__(f"The TV did not answer in time ({what}). Make sure it is on, then try again.")
        self.what = what


class Unreachable(FrameError):
    """Network-level failure: host down, socket closed, TLS failure."""

    code = "unreachable"

    def __init__(self, detail: str) -> None:
        super().__init__(f"Cannot reach the TV: {detail}")
        self.detail = detail


class TVRefused(FrameError):
    """The TV answered the request with an error event (for example -7 on some ``select_image`` forms)."""

    code = "tv_refused"

    def __init__(self, request: str, error_code: str) -> None:
        super().__init__(f"The TV refused `{request}` (error {error_code}).")
        self.request, self.error_code = request, error_code


class ProtocolError(FrameError):
    """The TV answered something this code does not understand."""

    code = "protocol"

    def __init__(self, detail: str) -> None:
        super().__init__(f"Unexpected answer from the TV: {detail}")


class NotAFrame(FrameError):
    code = "not_frame"

    def __init__(self) -> None:
        super().__init__("This TV does not report Frame / Art Mode support.")


class Gone(FrameError):
    code = "gone"

    def __init__(self) -> None:
        super().__init__("This picture no longer exists on the TV.")


# --------------------------------------------------------------------------------------------- helpers
def as_int(v: Any) -> int | None:
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v)
    if isinstance(v, str):
        try:
            return int(v.strip())
        except ValueError:
            return None
    return None


def as_str(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def as_bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        return v.strip().lower() in ("true", "yes", "on", "1")
    return False


def json_object(s: Any) -> dict | None:
    if isinstance(s, dict):
        return s
    if not isinstance(s, (str, bytes, bytearray)):
        return None
    try:
        v = json.loads(s)
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def no_verify_context() -> ssl.SSLContext:
    """The TV presents a self-signed certificate; there is nothing to verify it against."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def parse_frame(data: bytes | str) -> tuple[dict, bytes | None]:
    """One websocket message -> (json, trailing binary).

    Art API 0.97 appends the file bytes after the JSON in the same binary message.
    """
    if isinstance(data, str):
        obj = json_object(data)
        if obj is None:
            raise ProtocolError("message is not JSON")
        return obj, None
    obj = json_object(data)
    if obj is not None:
        return obj, None
    start = data.find(b"{")
    if start < 0:
        raise ProtocolError("JSON start not found")
    depth = 0
    end = None
    for i in range(start, len(data)):
        b = data[i]
        if b == 0x7B:
            depth += 1
        elif b == 0x7D:
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end is None:
        raise ProtocolError("JSON end not found")
    obj = json_object(data[start:end])
    if obj is None:
        raise ProtocolError("embedded JSON is invalid")
    tail = data[end:]
    if tail[:1] == b"\n":
        tail = tail[1:]
    return obj, (bytes(tail) or None)


def channel_url(host: str, port: int, tls: bool, client_name: str, token: str | None,
                endpoint: str = ART_ENDPOINT) -> str:
    name = base64.b64encode(client_name.encode()).decode()
    url = f"{'wss' if tls else 'ws'}://{host}:{port}/api/v2/channels/{endpoint}?name={quote(name, safe='')}"
    if tls and token:
        url += f"&token={quote(token, safe='')}"
    return url


# --------------------------------------------------------------------------------------------- websocket
class ArtChannel:
    """One websocket conversation with the TV's Art app."""

    def __init__(self, session: aiohttp.ClientSession, host: str, port: int, tls: bool, client_name: str,
                 token: str | None, ssl_context: ssl.SSLContext | None = None, log: Log | None = None) -> None:
        self.host, self.port, self.tls = host, port, tls
        self.client_name = client_name
        self.token = token
        self._session = session
        self._ssl = ssl_context
        self._log = log or (lambda _m: None)
        self._ws: aiohttp.ClientWebSocketResponse | None = None

    async def open(self, timeout: float) -> None:
        """Connect, wait for ``ms.channel.connect`` (it carries the token once the user has accepted on the TV),
        then ``ms.channel.ready``. Start-up chatter (``ed.edenTV.update``, ``ms.voiceApp.hide``...) is skipped."""
        deadline = time.monotonic() + timeout
        url = channel_url(self.host, self.port, self.tls, self.client_name, self.token)
        try:
            self._ws = await asyncio.wait_for(
                self._session.ws_connect(url, ssl=(self._ssl if self.tls else None), heartbeat=None,
                                         max_msg_size=MAX_WS_MESSAGE, autoping=True),
                timeout=min(timeout, 12))
        except asyncio.TimeoutError as e:
            raise Unreachable("no answer on the Art port") from e
        except (aiohttp.ClientError, OSError) as e:
            raise Unreachable(str(e)[:160] or type(e).__name__) from e
        connected = False
        try:
            while True:
                obj, _ = await self._next(deadline, "art channel ready" if connected else "connection accepted on the TV")
                event = obj.get("event", "*")
                if event == "ms.channel.connect":
                    data = obj.get("data")
                    tok = as_str(data.get("token")) if isinstance(data, dict) else None
                    if tok:
                        if tok != self.token:
                            self._log("new token received from the TV")
                        self.token = tok
                    connected = True
                elif event == "ms.channel.ready" and connected:
                    return
                elif event == "ms.channel.unauthorized":
                    raise Unauthorized()
                elif event == "ms.channel.timeOut":
                    raise Timeout("the request on the TV screen was not answered")
                elif event == "ms.error":
                    data = obj.get("data")
                    raise Unreachable(as_str(data.get("message")) if isinstance(data, dict) else "ms.error")
                else:
                    self._log(f"start-up event ignored: {event}")
        except BaseException:
            await self.close()
            raise

    async def close(self) -> None:
        ws, self._ws = self._ws, None
        if ws is not None and not ws.closed:
            try:
                await asyncio.wait_for(ws.close(), timeout=3)
            except (asyncio.TimeoutError, aiohttp.ClientError, OSError):
                pass

    async def _next(self, deadline: float, what: str) -> tuple[dict, bytes | None]:
        ws = self._ws
        if ws is None:
            raise Unreachable("not connected")
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise Timeout(what)
            try:
                msg = await asyncio.wait_for(ws.receive(), timeout=remaining)
            except asyncio.TimeoutError as e:
                raise Timeout(what) from e
            if msg.type in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                try:
                    return parse_frame(msg.data)
                except ProtocolError:
                    self._log(f"unparsable frame ignored ({len(msg.data)} bytes)")
                    continue
            if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSING, aiohttp.WSMsgType.CLOSED):
                raise Unreachable("connection closed by the TV")
            if msg.type == aiohttp.WSMsgType.ERROR:
                raise Unreachable(str(ws.exception())[:160])

    async def emit(self, request: dict) -> None:
        """``ms.channel.emit`` / ``art_app_request`` with the request JSON-encoded in ``data``."""
        if self._ws is None:
            raise Unreachable("not connected")
        outer = {"method": "ms.channel.emit",
                 "params": {"event": "art_app_request", "to": "host", "data": json.dumps(request)}}
        try:
            await self._ws.send_str(json.dumps(outer))
        except (aiohttp.ClientError, OSError, RuntimeError) as e:
            raise Unreachable(str(e)[:160]) from e

    async def send_binary(self, payload: bytes) -> None:
        if self._ws is None:
            raise Unreachable("not connected")
        try:
            await self._ws.send_bytes(payload)
        except (aiohttp.ClientError, OSError, RuntimeError) as e:
            raise Unreachable(str(e)[:160]) from e

    async def request(self, req: dict, *, wait_sub: str | None = None, request_id: str | None = None,
                      timeout: float = 15) -> dict:
        """Send a request (``id`` and ``request_id`` set to a fresh uuid) and wait for its answer."""
        rid = request_id or str(uuid.uuid4())
        payload = {**req, "id": rid, "request_id": rid}
        await self.emit(payload)
        return await self.wait_d2d(rid, wait_sub, time.monotonic() + timeout, str(req.get("request", "request")))

    async def wait_d2d(self, request_id: str | None, sub: str | None, deadline: float, what: str) -> dict:
        """Wait for the matching ``d2d_service_message``. An ``error`` sub-event becomes :class:`TVRefused`."""
        while True:
            obj, binary = await self._next(deadline, what)
            if obj.get("event") != "d2d_service_message":
                continue
            payload = json_object(obj.get("data"))
            if payload is None:
                continue
            msg_id = as_str(payload.get("request_id")) or as_str(payload.get("id"))
            if request_id is not None and msg_id != request_id:
                continue
            if binary is not None:
                payload["binary"] = binary
            sub_event = payload.get("event", "*")
            if sub_event == "error":
                req = what
                rd = json_object(payload.get("request_data"))
                if rd and isinstance(rd.get("request"), str):
                    req = rd["request"]
                raise TVRefused(req, as_str(payload.get("error_code")) or "unknown")
            if sub is None or sub_event == sub:
                return payload


# --------------------------------------------------------------------------------------------- file socket
class ConnInfo:
    """Where the TV waits for (or serves) a file."""

    def __init__(self, payload: dict, fallback_host: str) -> None:
        raw = json_object(payload.get("conn_info"))
        port = as_int(raw.get("port")) if raw else None
        if raw is None or port is None:
            raise ProtocolError("missing conn_info in the TV answer")
        self.ip = as_str(raw.get("ip")) or fallback_host
        self.port = port
        self.secured = as_bool(raw.get("secured"))
        self.key = as_str(raw.get("key"))


class D2DSocket:
    """Frame format, both ways: uint32-be header length, header JSON, then the file bytes."""

    def __init__(self, info: ConnInfo, ssl_context: ssl.SSLContext | None) -> None:
        self._info = info
        self._ssl = ssl_context if info.secured else None
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None

    async def connect(self, timeout: float = 10) -> None:
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self._info.ip, self._info.port, ssl=self._ssl), timeout=timeout)
        except asyncio.TimeoutError as e:
            raise Timeout("transfer socket connect") from e
        except OSError as e:
            raise Unreachable(f"transfer socket: {e}") from e

    async def send_file(self, header: dict, data: bytes, chunk: int = 256 * 1024) -> None:
        """Hand the file over in pieces, waiting for each to leave. The socket must stay open afterwards until
        the TV confirms on the websocket: closing at once can drop what is still on its way."""
        if self._writer is None:
            raise Unreachable("transfer socket not connected")
        head = json.dumps(header).encode()
        try:
            self._writer.write(len(head).to_bytes(4, "big") + head)
            for off in range(0, len(data), chunk):
                self._writer.write(data[off:off + chunk])
                await self._writer.drain()
            await self._writer.drain()
        except OSError as e:
            raise Unreachable(f"transfer send: {e}") from e

    async def receive_file(self) -> tuple[dict, bytes]:
        if self._reader is None:
            raise Unreachable("transfer socket not connected")
        try:
            length = int.from_bytes(await self._reader.readexactly(4), "big")
            if not 0 < length < MAX_HEADER:
                raise ProtocolError(f"bad transfer header length {length}")
            header = json_object(await self._reader.readexactly(length))
            if header is None:
                raise ProtocolError("bad transfer header")
            size = as_int(header.get("fileLength")) or 0
            return header, await self._reader.readexactly(size)
        except asyncio.IncompleteReadError as e:
            raise Unreachable("transfer socket closed by the TV") from e
        except OSError as e:
            raise Unreachable(f"transfer receive: {e}") from e

    async def close(self) -> None:
        w, self._writer, self._reader = self._writer, None, None
        if w is not None:
            w.close()
            try:
                await asyncio.wait_for(w.wait_closed(), timeout=2)
            except (asyncio.TimeoutError, OSError, ssl.SSLError):
                pass


# --------------------------------------------------------------------------------------------- remote key
async def remote_key(session: aiohttp.ClientSession, host: str, port: int, tls: bool, client_name: str,
                     token: str | None, key: str, hold: float = 0.0,
                     ssl_context: ssl.SSLContext | None = None, timeout: float = 8) -> str | None:
    """Press one key of the remote (``KEY_POWER``...), optionally holding it. Returns a new token if the TV sent one.

    This is the TV's general remote-control channel, not the Art channel: it is the only way to turn the
    screen fully off (a long press on the power key), which the Art channel cannot do.
    """
    url = channel_url(host, port, tls, client_name, token, REMOTE_ENDPOINT)
    try:
        ws = await asyncio.wait_for(session.ws_connect(url, ssl=(ssl_context if tls else None), heartbeat=None),
                                    timeout=timeout)
    except asyncio.TimeoutError as e:
        raise Unreachable("no answer on the remote-control port") from e
    except (aiohttp.ClientError, OSError) as e:
        raise Unreachable(str(e)[:160] or type(e).__name__) from e
    new_token: str | None = None
    try:
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise Timeout("remote control ready")
            try:
                msg = await asyncio.wait_for(ws.receive(), timeout=remaining)
            except asyncio.TimeoutError as e:
                raise Timeout("remote control ready") from e
            if msg.type not in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                raise Unreachable("connection closed by the TV")
            obj = json_object(msg.data) or {}
            event = obj.get("event")
            if event == "ms.channel.connect":
                data = obj.get("data")
                tok = as_str(data.get("token")) if isinstance(data, dict) else None
                if tok and tok != token:
                    new_token = tok
                break
            if event == "ms.channel.unauthorized":
                raise Unauthorized()
            if event == "ms.channel.timeOut":
                raise Timeout("the request on the TV screen was not answered")

        def cmd(action: str) -> str:
            return json.dumps({"method": "ms.remote.control",
                               "params": {"Cmd": action, "DataOfCmd": key, "Option": "false",
                                          "TypeOfRemote": "SendRemoteKey"}})
        try:
            if hold > 0:
                await ws.send_str(cmd("Press"))
                await asyncio.sleep(hold)
                await ws.send_str(cmd("Release"))
            else:
                await ws.send_str(cmd("Click"))
            await asyncio.sleep(0.4)  # let the frame leave before closing
        except (aiohttp.ClientError, OSError, RuntimeError) as e:
            raise Unreachable(str(e)[:160]) from e
        return new_token
    finally:
        if not ws.closed:
            try:
                await asyncio.wait_for(ws.close(), timeout=3)
            except (asyncio.TimeoutError, aiohttp.ClientError, OSError):
                pass
