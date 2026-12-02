"""A fake Samsung The Frame TV, speaking the Art-app protocol the way the reference client (samsungtvws) expects.

Used by the tests, and runnable on its own to try the integration without a TV:

    python tests/fake_tv.py --port 8001 --name "Living room" --art-dir tests/fixtures/art

Its switches (refuse a batch of thumbnails, never answer a rotation command, refuse a matte...) reproduce
behaviours seen on real Frames from 2020 to 2026. Paths under /_test/ are test controls, not part of a real TV.
"""
from __future__ import annotations

import io
import json
import socket
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from PIL import Image
from websockets.sync.server import serve


def _jpeg(color: tuple[int, int, int], size=(480, 270)) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "JPEG")
    return b.getvalue()


def _thumb_of(data: bytes) -> bytes:
    """What a TV keeps as the thumbnail of a picture it received."""
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
        im.thumbnail((480, 480))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=80)
        return b.getvalue()
    except Exception:
        return _jpeg((20, 90, 200))


class FakeFrame:
    def __init__(self, host="127.0.0.1", port=0, name="Salon", api_version="4.3.4.0", resolution="3840x2160", send_token=True,
                 ssl_context=None, mac="AA:BB:CC:DD:EE:FF", model="QE55LS03", frame=True):
        self.send_token = send_token
        self.mac, self.model, self.frame = mac, model, frame
        self.power = "on"            # "standby": the screen is off, the TV still answers on the network
        self.keys: list[dict] = []   # what arrived on the remote-control channel
        self.sockets: set = set()    # open Art connections, for the events a TV sends on its own
        self.require_token = False   # refuse connections that do not present the token (after pairing)
        self.pair_delay = 0.0        # seconds before the "request" on the TV is accepted
        self.decline_pairing = False
        self.host, self.name, self.api_version, self.resolution = host, name, api_version, resolution
        self.art: dict[str, dict[str, Any]] = {}
        self.art_mode = "on"
        self.current: str | None = None
        self.rotation = {"value": "off", "type": "shuffleslideshow", "category_id": "MY-C0002"}
        self.brightness = 5
        self.color_temperature = 0
        self.fail_next_uploads = 0
        self.hang_uploads = False
        self.slow = 0.0   # seconds a "show" or an upload takes, like a real TV (0 = instant, for the unit tests)
        self.chatty_delete = False
        self.ignore_select = False
        self.rotation_unreadable = False
        self.thumb_override: dict = {}
        self.reject_thumbnail_list = False  # some 2020-2021 Frames (LS03/LS03T) refuse the batched request
        self.rotation_silent = False
        self.silent_reads: set = set()
        self.rotation_cmd = "set_auto_rotation_status"
        self.reject_categories = set()
        self.select_requires_artmode = False
        self.ws_connects = 0
        self.refuse_connects = 0   # the next N connections are answered "unauthorized", like a TV that is waking up
        self.uploads_received: list[dict] = []
        self.lock = threading.Lock()
        self.ssl_context = ssl_context   # also used for the transfer sockets, like a real Frame ("secured": true)
        # ssl_context: optional self-signed TLS, like a real TV on port 8002 (used by the iOS tests)
        self._server = serve(self._handler, "0.0.0.0", port, process_request=self._http, max_size=None, ping_interval=None,
                             ssl=ssl_context)
        self.port = self._server.socket.getsockname()[1]
        self._t = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._t.start()
        self._n = 0
        self._closed = False
        self.token = "tok-" + uuid.uuid4().hex[:6]

    # ---- seed
    def add_art(self, color=(200, 30, 30), matte="shadowbox_polar", thumb: bytes | None = None) -> str:
        with self.lock:
            self._n += 1
            cid = f"MY_F{self._n:04d}"
            self.art[cid] = {"content_id": cid, "category_id": "MY-C0002", "matte_id": matte,
                             "portrait_matte_id": matte, "width": 3840, "height": 2160,
                             "image_date": "2026:01:01 10:00:00", "thumb": thumb or _jpeg(color)}
            return cid

    def close(self):
        if not self._closed:
            self._closed = True
            self._server.shutdown()

    # ---- HTTP REST
    def _http(self, conn, request):
        if request.headers.get("Upgrade", "").lower() == "websocket":
            return None
        # test control (not part of a real TV): what the TV holds now, and "refuse the next N connections"
        if request.path.startswith("/_test/state"):
            with self.lock:
                last = None
                if self.uploads_received:
                    u = self.uploads_received[-1]
                    last = {"bytes": u["bytes"], "type": u["type"], "jpeg": u["data"][:2] == b"\xff\xd8"}
                    try:
                        last["width"], last["height"] = Image.open(io.BytesIO(u["data"])).size
                    except Exception:
                        pass
                body = json.dumps({"last_upload": last, "art_mode": self.art_mode, "brightness": self.brightness,
                                   "color_temperature": self.color_temperature, "rotation": self.rotation,
                                   "current": self.current, "count": len(self.art), "uploads": len(self.uploads_received),
                                   "ws_connects": self.ws_connects, "refuse_connects": self.refuse_connects})
            r = conn.respond(200, body)
            r.headers["Content-Type"] = "application/json"
            return r
        if request.path.startswith("/_test/artmode"):       # as if someone pressed the remote
            self.set_art_mode(request.path.partition("on=")[2] != "0")
            return conn.respond(200, self.art_mode)
        if request.path.startswith("/_test/power"):
            self.power = "on" if request.path.partition("on=")[2] != "0" else "standby"
            return conn.respond(200, self.power)
        if request.path.startswith("/_test/batchrefuse"):
            self.reject_thumbnail_list = request.path.partition("on=")[2] != "0"
            return conn.respond(200, str(self.reject_thumbnail_list))
        if request.path.startswith("/_test/refuse"):
            self.refuse_connects = int(request.path.partition("n=")[2] or "1")
            return conn.respond(200, str(self.refuse_connects))
        if request.path.rstrip("/") == "/api/v2":
            body = json.dumps({"name": self.name, "id": "uuid:" + self.mac.replace(":", "").lower(), "device": {
                "FrameTVSupport": "true" if self.frame else "false", "modelName": self.model, "wifiMac": self.mac,
                "duid": "uuid:" + self.mac.replace(":", "").lower(), "firmwareVersion": "T-FAKE-1000.0",
                "resolution": self.resolution, "PowerState": self.power, "TokenAuthSupport": "true"}})
            r = conn.respond(200, body)
            r.headers["Content-Type"] = "application/json"
            return r
        return conn.respond(404, "not found")

    # ---- websocket
    def _handler(self, ws):
        self.ws_connects += 1
        path = ws.request.path
        presented = "token=" in path
        if self.refuse_connects > 0:
            self.refuse_connects -= 1
            ws.send(json.dumps({"event": "ms.channel.unauthorized"}))
            return
        if not presented:
            if self.require_token and self.decline_pairing:
                ws.send(json.dumps({"event": "ms.channel.unauthorized"}))
                return
            if self.pair_delay:
                time.sleep(self.pair_delay)   # the request stays on the TV screen until someone accepts it
        if "samsung.remote.control" in path:
            return self._remote(ws)
        ws.send(json.dumps({"event": "ms.channel.connect", "data": ({"token": self.token} if self.send_token else {})}))
        ws.send(json.dumps({"event": "ms.channel.ready"}))
        self.sockets.add(ws)
        try:
            for raw in ws:
                if isinstance(raw, bytes):
                    self._on_binary_upload(ws, raw)
                    continue
                msg = json.loads(raw)
                if msg.get("method") != "ms.channel.emit":
                    continue
                req = json.loads(msg["params"]["data"])
                self._on_request(ws, req)
        except Exception:
            pass
        finally:
            self.sockets.discard(ws)

    def _remote(self, ws):
        """The remote-control channel: keys only. Holding the power key switches the screen off."""
        ws.send(json.dumps({"event": "ms.channel.connect", "data": ({"token": self.token} if self.send_token else {})}))
        pressed: dict[str, float] = {}
        try:
            for raw in ws:
                p = json.loads(raw).get("params", {})
                key, cmd = p.get("DataOfCmd"), p.get("Cmd")
                held = 0.0
                if cmd == "Press":
                    pressed[key] = time.time()
                    continue
                if cmd == "Release":
                    held = time.time() - pressed.pop(key, time.time())
                self.keys.append({"key": key, "cmd": cmd, "held": round(held, 2)})
                if key == "KEY_POWER":
                    if held >= 2.0:
                        self.power = "standby"
                        self.art_mode = "off"
                    elif self.power != "on":
                        self.power = "on"
                    else:
                        self.set_art_mode(self.art_mode != "on")
        except Exception:
            pass

    def emit(self, **fields):
        """An event the TV sends on its own (Art Mode switched with the remote, rotation moved on...)."""
        msg = json.dumps({"event": "d2d_service_message", "data": json.dumps(fields)})
        for s in list(self.sockets):
            try:
                s.send(msg)
            except Exception:
                self.sockets.discard(s)

    def set_art_mode(self, on: bool):
        self.art_mode = "on" if on else "off"
        self.emit(event="art_mode_changed", status=self.art_mode)

    def rotate(self):
        """What the TV's own rotation does: move to the next picture and tell whoever is listening."""
        ids = list(self.art)
        if ids:
            self.current = ids[(ids.index(self.current) + 1) % len(ids)] if self.current in ids else ids[0]
            self.emit(event="image_selected", content_id=self.current)

    def _reply(self, ws, req: dict, **fields: Any):
        rid = req.get("request_id") or req.get("id")
        payload = {"request_id": rid, "id": rid, **fields}
        ws.send(json.dumps({"event": "d2d_service_message", "data": json.dumps(payload)}))

    def _on_request(self, ws, req: dict):
        r = req["request"]
        if r == "api_version" or r == "get_api_version":
            return self._reply(ws, req, event="api_version", version=self.api_version)
        if r == "get_content_list":
            items = [{k: v for k, v in a.items() if k != "thumb"} for a in self.art.values()]
            if getattr(self, "list_favs_twice", False):
                items += [dict(a, category_id="MY-C0004", favorite="yes") for a in items if a["content_id"].startswith("MY_F")]
            items.append({"content_id": "SAM-S0001", "category_id": "MY-C0008", "width": 3840, "height": 2160})
            return self._reply(ws, req, event="content_list", content_list=json.dumps(items))
        if r == "get_current_artwork":
            return self._reply(ws, req, event="current_artwork", content_id=self.current)
        if r == "get_artmode_status":
            return self._reply(ws, req, event="artmode_status", value=self.art_mode)
        if r == "set_artmode_status":
            self.art_mode = req["value"]
            return self._reply(ws, req, event="art_mode_changed", status=self.art_mode)
        if r == "get_artmode_settings":
            return self._reply(ws, req, event="artmode_settings",
                               data=json.dumps([{"item": "brightness", "value": str(self.brightness), "min": "1", "max": "10"},
                                                {"item": "color_temperature", "value": str(self.color_temperature),
                                                 "min": "-5", "max": "5"},
                                                {"item": "motion_sensitivity", "value": "2"},
                                                {"item": "motion_timer", "value": "30"},
                                                {"item": "brightness_sensor_setting", "value": "off"}]))
        if r == "set_brightness":
            self.brightness = int(req["value"])
            return self._reply(ws, req, event="brightness_changed", value=self.brightness)
        if r == "set_color_temperature":
            self.color_temperature = max(-5, min(5, int(req["value"])))
            return self._reply(ws, req, event="color_temperature_changed", value=self.color_temperature)
        if r in self.silent_reads:
            return  # never answers this read
        if r == "get_slideshow_status" and not self.rotation_unreadable:
            return self._reply(ws, req, event="slideshow_status", **self.rotation)
        if r in ("get_auto_rotation_status", "get_slideshow_status") and self.rotation_unreadable:
            return self._reply(ws, req, event="error", error_code="-1", request_data=json.dumps({"request": r}))
        if r == "get_auto_rotation_status":
            return self._reply(ws, req, event="auto_rotation_status", **self.rotation)
        if r in ("set_slideshow_status", "set_auto_rotation_status") and r != self.rotation_cmd:
            return self._reply(ws, req, event="error", error_code="-1", request_data=json.dumps({"request": r}))
        if r == "set_auto_rotation_status" and self.rotation_silent:
            self.rotation = {"value": req["value"], "type": req["type"], "category_id": req["category_id"]}
            return  # applied, never acknowledged
        if r == "set_slideshow_status":
            self.rotation = {"value": req["value"], "type": req["type"], "category_id": req["category_id"]}
            return self._reply(ws, req, event="slideshow_changed", **self.rotation)
        if r == "set_auto_rotation_status":
            self.rotation = {"value": req["value"], "type": req["type"], "category_id": req["category_id"]}
            return self._reply(ws, req, event="auto_rotation_changed", **self.rotation)
        if r == "get_matte_list":
            return self._reply(ws, req, event="matte_list",
                               matte_type_list=json.dumps([{"matte_type": "modern"}, {"matte_type": "shadowbox"}]),
                               matte_color_list=json.dumps([{"color": "black"}, {"color": "polar"}]))
        if r == "select_image" and req.get("category_id") in self.reject_categories:
            return self._reply(ws, req, event="error", error_code="-7", request_data=json.dumps({"request": "select_image"}))
        if r == "select_image":
            if self.slow:
                time.sleep(self.slow)
            self.last_select = {"content_id": req["content_id"], "category_id": req.get("category_id")}
            if not self.ignore_select and not (self.select_requires_artmode and self.art_mode != "on"):
                self.current = req["content_id"]
            return self._reply(ws, req, event="image_selected", content_id=self.current)
        if r == "change_matte":
            # like the real Frames (2026-11-18): -7 for the picture on screen, and -7 when removing the matte
            # while the portrait matte stays set
            it = self.art[req["content_id"]]
            pm = req.get("portrait_matte_id")
            keeps_portrait = (pm if pm is not None else it.get("portrait_matte_id")) not in (None, "none")
            if req["content_id"] == self.current or (req["matte_id"] == "none" and keeps_portrait):
                return self._reply(ws, req, event="error", error_code="-7", request_data=json.dumps({"request": r}))
            it["matte_id"] = req["matte_id"]
            if pm is not None:
                it["portrait_matte_id"] = pm
            return self._reply(ws, req, event="matte_changed")
        if r == "change_favorite":
            if req["content_id"] in self.art:
                self.art[req["content_id"]]["favorite"] = "yes" if req["status"] == "on" else "no"
            return self._reply(ws, req, event="favorite_changed", content_id=req["content_id"], status=req["status"])
        if r == "delete_image_list" and self.chatty_delete:
            for _ in range(400):  # keeps the socket alive with unrelated frames, never answers the request
                ws.send(json.dumps({"event": "d2d_service_message", "data": json.dumps({"event": "noise", "request_id": "other"})}))
                time.sleep(0.1)
            return
        if r == "delete_image_list":
            for c in req["content_id_list"]:
                self.art.pop(c["content_id"], None)
            return self._reply(ws, req, event="image_deleted", content_id_list=json.dumps(req["content_id_list"]))
        if r == "get_thumbnail_list":
            if self.reject_thumbnail_list:
                return self._reply(ws, req, event="error", error_code="-1", request_data=json.dumps({"request": r}))
            return self._d2d_thumbs(ws, req, [c["content_id"] for c in req["content_id_list"]])
        if r == "get_thumbnail":
            return self._d2d_thumbs(ws, req, [req["content_id"]])
        if r == "send_image":
            return self._d2d_receive(ws, req)
        self._reply(ws, req, event="error", error_code="-1", request_data=json.dumps({"request": r}))

    def _listen(self):
        srv = socket.socket()
        srv.bind((self.host, 0))
        srv.listen(1)
        srv.settimeout(10)
        return srv

    def _d2d_thumbs(self, ws, req, ids):
        srv = self._listen()
        info = {"ip": self.host, "port": srv.getsockname()[1], "key": "k", "secured": self.ssl_context is not None}
        self._reply(ws, req, event="ms.channel.ready", conn_info=json.dumps(info))

        def serve_files():
            try:
                c, _ = srv.accept()
                if self.ssl_context is not None:
                    c = self.ssl_context.wrap_socket(c, server_side=True)
                present = [i for i in ids if i in self.art]
                for n, cid in enumerate(present):
                    data = self.thumb_override.get(cid, self.art[cid]["thumb"])
                    hdr = json.dumps({"num": n, "total": len(present), "fileLength": len(data),
                                      "fileID": cid, "fileType": "jpg"}).encode()
                    c.sendall(len(hdr).to_bytes(4, "big") + hdr + data)
                c.close()
            except Exception:
                pass
            finally:
                srv.close()
        threading.Thread(target=serve_files, daemon=True).start()

    def _d2d_receive(self, ws, req):
        if self.hang_uploads:
            return  # never answers, like a stuck firmware
        if self.fail_next_uploads > 0:
            self.fail_next_uploads -= 1
            return self._reply(ws, req, event="error", error_code="-2", request_data=json.dumps({"request": "send_image"}))
        srv = self._listen()
        secured = self.ssl_context is not None
        info = {"ip": self.host, "port": srv.getsockname()[1], "key": "seckey", "secured": secured}
        self._reply(ws, req, event="ready_to_use", conn_info=json.dumps(info))

        def recv_file():
            try:
                c, _ = srv.accept()
                c.settimeout(10)
                if secured:
                    c = self.ssl_context.wrap_socket(c, server_side=True)

                def exact(n):
                    buf = b""
                    while len(buf) < n:
                        # over TLS, read like a TV on Wi-Fi: small pieces, slower than the sender writes.
                        # A sender that drops the connection before everything is read is then caught.
                        ch = c.recv(min(n - len(buf), 16384) if secured else n - len(buf))
                        if not ch:
                            raise EOFError
                        buf += ch
                        if secured:
                            time.sleep(0.002)
                    return buf
                hl = int.from_bytes(exact(4), "big")
                hdr = json.loads(exact(hl))
                data = exact(hdr["fileLength"])
                c.close()
                if self.slow:
                    time.sleep(self.slow * 1.5)
                with self.lock:
                    self._n += 1
                    cid = f"MY_F{self._n:04d}"
                    self.uploads_received.append({"content_id": cid, "bytes": len(data), "type": hdr["fileType"],
                                                  "matte": req.get("matte_id"), "data": data})
                    self.art[cid] = {"content_id": cid, "category_id": "MY-C0002", "matte_id": req.get("matte_id"),
                                     "portrait_matte_id": req.get("portrait_matte_id"), "width": 3840,
                                     "height": 2160, "image_date": req.get("image_date"), "thumb": _thumb_of(data)}
                self._reply(ws, req, event="image_added", content_id=cid)
            except Exception as e:
                # the file did not arrive whole: say so at once, like a TV answering error -1
                print(f"transfer failed: {type(e).__name__}: {e}", flush=True)
                try:
                    self._reply(ws, req, event="error", error_code="-1", request_data=json.dumps({"request": "send_image"}))
                except Exception:
                    pass
            finally:
                srv.close()
        threading.Thread(target=recv_file, daemon=True).start()

    def _on_binary_upload(self, ws, raw: bytes):  # Art API 0.97 path
        hl = int.from_bytes(raw[:2], "big")
        outer = json.loads(raw[2:2 + hl])
        inner = json.loads(outer["params"]["data"])
        data = raw[2 + hl:]
        with self.lock:
            self._n += 1
            cid = f"MY_F{self._n:04d}"
            self.uploads_received.append({"content_id": cid, "bytes": len(data), "type": inner["file_type"],
                                          "matte": inner.get("matte_id"), "data": data})
            self.art[cid] = {"content_id": cid, "category_id": "MY-C0002", "matte_id": inner.get("matte_id"),
                             "portrait_matte_id": None, "width": 3840, "height": 2160, "image_date": "", "thumb": _jpeg((9, 9, 9))}
        self._reply(ws, inner, event="image_added", content_id=cid)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--name", default="Fake Frame")
    ap.add_argument("--seed", type=int, default=6)
    ap.add_argument("--art-dir", help="folder of .jpg files used as thumbnails of the seeded images")
    ap.add_argument("--slow", type=float, default=0.0, help="seconds a display or an upload takes, like a real TV")
    ap.add_argument("--current", type=int, help="index of the seeded image the TV displays at start")
    ap.add_argument("--tls-cert", help="PEM certificate: serve wss/https like a real TV on 8002")
    ap.add_argument("--tls-key", help="PEM private key for --tls-cert")
    ap.add_argument("--mac", default="AA:BB:CC:DD:EE:FF")
    ap.add_argument("--model", default="QE55LS03")
    ap.add_argument("--host", default="127.0.0.1", help="address the TV announces for its transfer sockets")
    ap.add_argument("--rotate", type=float, default=0.0, help="seconds between pictures, like the TV's own rotation")
    a = ap.parse_args()
    ctx = None
    if a.tls_cert:
        import ssl
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(a.tls_cert, a.tls_key)
        ctx.num_tickets = 0   # no message from the TV after the handshake
    tv = FakeFrame(host=a.host, port=a.port, name=a.name, ssl_context=ctx, mac=a.mac, model=a.model)
    pictures = sorted(Path(a.art_dir).glob("*.jpg")) if a.art_dir else []
    for i in range(max(a.seed, len(pictures)) if pictures else a.seed):
        if i < len(pictures):
            tv.add_art(thumb=pictures[i].read_bytes())   # real paintings: the iOS screenshots look like the app
        else:
            tv.add_art((40 * i % 255, 120, 255 - 30 * i))
    tv.slow = a.slow
    if a.current is not None:
        tv.current = list(tv.art)[a.current]
    print(f"Fake Frame '{a.name}' on {a.host}:{tv.port}" + (" (TLS)" if ctx else ""), flush=True)
    while True:
        time.sleep(a.rotate or 3600)
        if a.rotate and tv.art_mode == "on" and tv.rotation.get("value") != "off":
            tv.rotate()
