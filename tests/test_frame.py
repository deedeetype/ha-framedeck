"""The TV protocol, against the fake Frame. No Home Assistant here."""
from __future__ import annotations

import asyncio
import io

import pytest
from PIL import Image

from custom_components.framedeck.frame import protocol as proto
from custom_components.framedeck.frame.tv import (
    CATEGORY_MINE,
    FrameTV,
    Gone,
    Timeout,
    TVRefused,
    Unauthorized,
    Unreachable,
    normalise_rotation,
    probe,
)
from conftest import picture, quick


# ------------------------------------------------------------------------------------------------ wire format
def test_parse_frame_plain_and_with_binary_tail():
    obj, tail = proto.parse_frame('{"event":"x","data":{"a":1}}')
    assert obj["event"] == "x" and tail is None
    obj, tail = proto.parse_frame(b'{"event":"y","n":{"k":1}}\nPICTURE')
    assert obj == {"event": "y", "n": {"k": 1}} and tail == b"PICTURE"
    with pytest.raises(proto.ProtocolError):
        proto.parse_frame(b"no json here")


def test_channel_url():
    """The name in base64, the token only over TLS."""
    secure = proto.channel_url("10.0.0.5", 8002, True, "FrameDeck HA", "12345678")
    assert secure == "wss://10.0.0.5:8002/api/v2/channels/com.samsung.art-app?name=RnJhbWVEZWNrIEhB&token=12345678"
    plain = proto.channel_url("10.0.0.5", 8001, False, "FrameDeck HA", "12345678")
    assert plain.startswith("ws://10.0.0.5:8001/") and "token" not in plain


def test_channel_url_matches_the_reference_client():
    """Same URL as samsungtvws builds, when that library is around (it is not needed otherwise)."""
    art = pytest.importorskip("samsungtvws.art")
    ref = art.SamsungTVArt(host="10.0.0.5", port=8002, token="12345678", name="FrameDeck HA")
    assert proto.channel_url("10.0.0.5", 8002, True, "FrameDeck HA", "12345678") == ref._format_websocket_url("com.samsung.art-app")


def test_value_helpers():
    assert proto.as_int("7") == 7 and proto.as_int("x") is None and proto.as_int(3.9) == 3
    assert proto.as_bool("Yes") and proto.as_bool("on") and not proto.as_bool("off") and not proto.as_bool(None)
    assert proto.json_object('{"a":1}') == {"a": 1} and proto.json_object("[1]") is None


def test_normalise_rotation():
    r = normalise_rotation({"value": "15", "type": "slideshow", "category_id": "MY-C0004"})
    assert (r.enabled, r.minutes, r.shuffle, r.category_id, r.known) == (True, 15, False, "MY-C0004", True)
    r = normalise_rotation({"value": "off", "type": "shuffleslideshow"})
    assert (r.enabled, r.minutes, r.shuffle, r.known) == (False, 0, True, True)
    assert normalise_rotation(None).known is False


# ------------------------------------------------------------------------------------------------ discovery
async def test_probe(fake, session):
    info = await probe(session, "127.0.0.1", ports=(fake.port,))
    assert info.frame and info.name == "Salon" and info.model == "QE55LS03" and info.mac == "AA:BB:CC:DD:EE:FF"
    assert info.resolution == "3840x2160" and info.is_on and info.device_id


async def test_probe_tls_and_html_name(fake_tls, session):
    """Over https with the TV's self-signed certificate; names arrive with HTML entities (50&quot;)."""
    fake_tls.name = "50&quot; The Frame"
    info = await FrameTV(session, "127.0.0.1", fake_tls.port, use_tls=True).info()
    assert info.name == '50" The Frame' and info.frame and info.mac == "AA:BB:CC:00:00:02"


async def test_probe_nothing_there(session):
    assert await probe(session, "127.0.0.1", ports=(9,), timeout=0.5) is None


async def test_probe_reports_standby(fake, session):
    fake.power = "standby"
    info = await probe(session, "127.0.0.1", ports=(fake.port,))
    assert info is not None and not info.is_on


# ------------------------------------------------------------------------------------------------ pairing
async def test_pair_stores_the_token(fake, session):
    seen = []
    tv = quick(FrameTV(session, "127.0.0.1", fake.port, use_tls=False, on_token=seen.append))
    assert not tv.is_paired
    assert await tv.pair() == "4.3.4.0"
    assert tv.token == fake.token and seen == [fake.token] and tv.is_paired


async def test_pair_legacy_api_version_request(fake, frame, monkeypatch):
    """Older firmwares only know get_api_version."""
    real = fake._on_request

    def old(ws, req):
        if req["request"] == "api_version":
            return fake._reply(ws, req, event="error", error_code="-1", request_data='{"request": "api_version"}')
        return real(ws, req)
    monkeypatch.setattr(fake, "_on_request", old)
    assert await frame.pair() == "4.3.4.0"


async def test_pair_declined(fake, session):
    fake.require_token = fake.decline_pairing = True
    tv = quick(FrameTV(session, "127.0.0.1", fake.port, use_tls=False))
    with pytest.raises(Unauthorized):
        await tv.pair()


async def test_token_is_sent_over_tls_only(fake_tls, frame_tls):
    await frame_tls.pair()
    assert frame_tls.token == fake_tls.token
    fake_tls.require_token = fake_tls.decline_pairing = True   # from now on, no token = refused
    lib = await frame_tls.library()
    assert len(lib.mine) == 6


async def test_refused_once_with_a_good_token_is_retried(fake_tls, frame_tls):
    """A TV that is waking up answers 'unauthorized' once to a token it accepts a second later."""
    await frame_tls.pair()
    fake_tls.refuse_connects = 1
    assert len((await frame_tls.library()).mine) == 6


async def test_refused_without_token_is_not_retried(fake, frame):
    fake.refuse_connects = 1
    before = fake.ws_connects
    with pytest.raises(Unauthorized):
        await frame.library()
    assert fake.ws_connects == before + 1


async def test_unreachable(session):
    tv = quick(FrameTV(session, "127.0.0.1", 9, use_tls=False))
    with pytest.raises(Unreachable):
        await tv.library()


# ------------------------------------------------------------------------------------------------ library
async def test_library(fake, frame):
    fake.current = "MY_F0003"
    lib = await frame.library()
    assert [a.content_id for a in lib.mine] == [f"MY_F000{i}" for i in range(1, 7)]
    assert lib.store_count == 1 and lib.current == "MY_F0003" and lib.art_mode is True
    assert lib.get("MY_F0003").matte_id == "shadowbox_polar" and lib.get("nope") is None


async def test_library_favourites_listed_twice(fake, frame):
    """The TV lists a favourite under 'My pictures' AND under 'Favourites': one picture, marked favourite."""
    fake.list_favs_twice = True
    lib = await frame.library()
    assert len(lib.mine) == 6 and all(a.favorite for a in lib.mine)


async def test_status_is_one_connection(fake, frame):
    fake.current = "MY_F0002"
    before = fake.ws_connects
    assert await frame.status() == (True, "MY_F0002")
    assert fake.ws_connects == before + 1


# ------------------------------------------------------------------------------------------------ thumbnails
async def test_thumbnails_in_batches(fake, frame):
    for i in range(14):
        fake.add_art((i * 10, 10, 10))
    ids = list(fake.art)
    seen = []
    got = await frame.thumbnails(ids, progress=lambda part: seen.append(len(part)))
    assert set(got) == set(ids) and seen == [8, 8, 4]
    assert Image.open(io.BytesIO(got[ids[0]])).size == (480, 270)


async def test_thumbnails_over_tls(fake_tls, frame_tls):
    got = await frame_tls.thumbnails(list(fake_tls.art))
    assert len(got) == 6


async def test_thumbnails_when_the_tv_refuses_the_batch(fake, frame):
    """LS03 2021 / LS03T 2020 answer error -1 to get_thumbnail_list: fall back to one by one."""
    fake.reject_thumbnail_list = True
    ids = list(fake.art)
    got = await frame.thumbnails(ids)
    assert set(got) == set(ids)


async def test_thumbnails_empty_file_is_skipped(fake, frame):
    fake.thumb_override["MY_F0002"] = b""
    got = await frame.thumbnails(list(fake.art))
    assert "MY_F0002" not in got and len(got) == 5


# ------------------------------------------------------------------------------------------------ upload
async def test_upload_and_show(fake, frame):
    data = picture(text="upload")
    cid = await frame.upload(data, matte="modern_black", show=True)
    up = fake.uploads_received[-1]
    assert up["content_id"] == cid and up["data"] == data and up["type"] == "jpg" and up["matte"] == "modern_black"
    assert fake.art[cid]["portrait_matte_id"] == "modern_black" and fake.current == cid


async def test_upload_over_tls_arrives_whole(fake_tls, frame_tls):
    """The fake reads slowly over TLS: a sender that closes the transfer socket too early loses the tail."""
    data = picture(size=(3840, 2160), text="big") * 3   # ~2-3 MB of bytes
    cid = await frame_tls.upload(data, file_type="jpeg")
    assert fake_tls.uploads_received[-1]["data"] == data and fake_tls.uploads_received[-1]["type"] == "jpg"
    assert cid in fake_tls.art


async def test_upload_png_keeps_its_type(fake, frame):
    await frame.upload(picture(fmt="PNG"), file_type="png")
    assert fake.uploads_received[-1]["type"] == "png"


async def test_upload_retries_once_when_the_tv_refuses(fake, frame):
    fake.fail_next_uploads = 1
    cid = await frame.upload(picture())
    assert cid in fake.art and len(fake.uploads_received) == 1


async def test_upload_gives_up_after_two_refusals(fake, frame):
    fake.fail_next_uploads = 2
    with pytest.raises(TVRefused):
        await frame.upload(picture())


async def test_upload_times_out_on_a_stuck_tv(fake, frame):
    fake.hang_uploads = True
    frame.upload_timeout = 0.6
    with pytest.raises(Timeout):
        await frame.upload(picture())
    assert not frame._lock.locked()


async def test_upload_old_art_api(fake, session):
    """Art API 0.97: the picture travels in one binary websocket message."""
    fake.api_version = "0.97"
    tv = quick(FrameTV(session, "127.0.0.1", fake.port, use_tls=False))
    data = picture()
    cid = await tv.upload(data, matte="shadowbox_polar")
    up = fake.uploads_received[-1]
    assert up["content_id"] == cid and up["data"] == data and up["type"] == "JPEG" and up["matte"] == "shadowbox_polar"


async def test_what_we_upload_is_what_the_reference_client_reads(fake, frame):
    """Cross-check with samsungtvws, when that library is around: it sees the picture we sent, and we see the one
    it sends."""
    SamsungTVArt = pytest.importorskip("samsungtvws.art").SamsungTVArt

    cid = await frame.upload(picture())

    def reference():
        art = SamsungTVArt(host="127.0.0.1", port=fake.port, timeout=10)
        try:
            ids = [it["content_id"] for it in art.available()]
            theirs = art.upload(picture(color=(10, 200, 10)), matte="none", portrait_matte="none", file_type="jpg")
            return ids, theirs
        finally:
            art.close()
    ids, theirs = await asyncio.get_running_loop().run_in_executor(None, reference)
    assert cid in ids
    assert (await frame.library()).get(theirs) is not None


# ------------------------------------------------------------------------------------------------ show
async def test_show_is_confirmed(fake, frame):
    r = await frame.show("MY_F0004")
    assert r.shown and r.current == "MY_F0004" and r.category_used == CATEGORY_MINE


async def test_show_switches_art_mode_on_first(fake, frame):
    fake.art_mode = "off"
    fake.select_requires_artmode = True
    assert (await frame.show("MY_F0002")).shown and fake.art_mode == "on"


async def test_show_tries_other_forms_when_one_is_refused(fake, frame):
    """Error -7 with the picture's category (seen on a QN50LS03D): the form without a category works."""
    fake.reject_categories = {CATEGORY_MINE}
    r = await frame.show("MY_F0005")
    assert r.shown and r.category_used is None


async def test_show_reports_a_tv_that_refuses_everything(fake, frame):
    fake.reject_categories = {CATEGORY_MINE, None}
    with pytest.raises(TVRefused):
        await frame.show("MY_F0005")


async def test_show_not_confirmed_is_reported_not_assumed(fake, frame):
    fake.ignore_select = True
    frame.verify_tries = 2
    r = await frame.show("MY_F0005")
    assert r.shown is False


async def test_show_a_picture_that_is_gone(fake, frame):
    with pytest.raises(Gone):
        await frame.show("MY_F9999")


# ------------------------------------------------------------------------------------------------ changes
async def test_delete_is_checked_against_the_tv(fake, frame):
    deleted, left = await frame.delete(["MY_F0001", "MY_F0002"])
    assert deleted == ["MY_F0001", "MY_F0002"] and left == [] and "MY_F0001" not in fake.art


async def test_delete_never_answered_does_not_hang(fake, frame):
    """A TV that keeps the socket busy with unrelated messages and never answers the request."""
    fake.chatty_delete = True
    frame.timeout = 0.8
    with pytest.raises(Timeout):
        await frame.delete(["MY_F0001"])
    assert not frame._lock.locked()


async def test_favourite(fake, frame):
    await frame.set_favourite("MY_F0002", True)
    assert (await frame.library()).get("MY_F0002").favorite is True
    await frame.set_favourite("MY_F0002", False)
    assert (await frame.library()).get("MY_F0002").favorite is False


async def test_matte_options(fake, frame):
    types, colours = await frame.matte_options()
    assert types == ["none", "modern", "shadowbox"] and colours == ["black", "polar"]


async def test_change_matte(fake, frame):
    changed, refused = await frame.change_matte(["MY_F0001", "MY_F0002"], "modern_black")
    assert changed == ["MY_F0001", "MY_F0002"] and refused == {}
    assert fake.art["MY_F0001"]["matte_id"] == "modern_black" and fake.art["MY_F0001"]["portrait_matte_id"] == "modern_black"


async def test_remove_matte_sends_both_orientations(fake, frame):
    """Removing only the landscape matte leaves 'none + shadowbox' and the TV answers -7."""
    changed, refused = await frame.change_matte(["MY_F0003"], "none")
    assert changed == ["MY_F0003"] and refused == {}
    assert fake.art["MY_F0003"]["portrait_matte_id"] == "none"


async def test_matte_of_the_picture_on_screen_is_refused_and_reported(fake, frame):
    fake.current = "MY_F0001"
    changed, refused = await frame.change_matte(["MY_F0001", "MY_F0002"], "modern_black")
    assert changed == ["MY_F0002"] and list(refused) == ["MY_F0001"] and "-7" in refused["MY_F0001"]
    assert fake.current == "MY_F0001"   # never shows another picture to get its way


# ------------------------------------------------------------------------------------------------ settings
async def test_art_mode_and_brightness(fake, frame):
    await frame.set_art_mode(False)
    assert fake.art_mode == "off"
    await frame.set_brightness(42)
    assert fake.brightness == 10 and await frame.brightness() == 10
    s = await frame.artmode_settings()
    assert s["brightness"] == "10" and "color_temperature" in s


async def test_rotation_newer_command(fake, frame):
    fake.rotation_cmd = "set_slideshow_status"
    rot, confirmed = await frame.set_rotation(15, shuffle=False)
    assert confirmed and (rot.minutes, rot.shuffle, rot.enabled) == (15, False, True)
    assert fake.rotation == {"value": "15", "type": "slideshow", "category_id": CATEGORY_MINE}


async def test_rotation_older_command(fake, frame):
    fake.rotation_cmd = "set_auto_rotation_status"
    rot, confirmed = await frame.set_rotation(60, shuffle=True)
    assert confirmed and rot.minutes == 60 and fake.rotation["value"] == "60"


async def test_rotation_off(fake, frame):
    fake.rotation = {"value": "30", "type": "slideshow", "category_id": CATEGORY_MINE}
    rot, confirmed = await frame.set_rotation(0, shuffle=True)
    assert confirmed and not rot.enabled and fake.rotation["value"] == "off"


async def test_rotation_applied_but_never_acknowledged(fake, frame):
    """Some firmwares apply the setting and stay silent: both commands are then sent without waiting."""
    fake.rotation_silent = True
    rot, confirmed = await frame.set_rotation(3, shuffle=True)
    assert confirmed and rot.minutes == 3 and fake.rotation["value"] == "3"


async def test_rotation_unreadable_is_reported_as_unconfirmed(fake, frame):
    fake.rotation_unreadable = True
    rot, confirmed = await frame.set_rotation(15, shuffle=True)
    assert confirmed is False and rot.known is False and rot.minutes == 15
    assert fake.rotation["value"] == "15"   # it was applied all the same


async def test_rotation_read_survives_a_silent_command(fake, frame):
    fake.silent_reads = {"get_slideshow_status"}
    fake.rotation = {"value": "720", "type": "shuffleslideshow", "category_id": CATEGORY_MINE}
    assert (await frame.read_rotation()).minutes == 720


# ------------------------------------------------------------------------------------------------ power
async def test_screen_off_holds_the_power_key(fake, frame):
    await frame.press_key("KEY_POWER", hold=2.1)
    assert fake.keys[-1]["key"] == "KEY_POWER" and fake.keys[-1]["held"] >= 2.0 and fake.power == "standby"


async def test_short_power_press_toggles_art_mode(fake, frame):
    await frame.press_key("KEY_POWER")
    assert fake.keys[-1] == {"key": "KEY_POWER", "cmd": "Click", "held": 0.0} and fake.art_mode == "off"


# ------------------------------------------------------------------------------------------------ concurrency
async def test_one_conversation_at_a_time(fake, frame):
    """Operations started together never overlap on the TV: it sees one open conversation at any moment."""
    most = 0
    real = fake._on_request

    def counting(ws, req):
        nonlocal most
        most = max(most, len(fake.sockets))
        return real(ws, req)
    fake._on_request = counting
    results = await asyncio.gather(frame.library(), frame.set_brightness(3), frame.library(), frame.status(),
                                   frame.thumbnails(list(fake.art)))
    assert len(results[0].mine) == 6 and fake.brightness == 3 and len(results[4]) == 6
    assert most == 1
    assert not frame._lock.locked()


async def test_busy_tv_is_reported(fake, frame):
    frame.lock_wait = 0.2
    await frame._lock.acquire()
    try:
        with pytest.raises(proto.FrameError, match="busy"):
            await frame.library()
    finally:
        frame._lock.release()
