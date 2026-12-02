"""The integration inside Home Assistant, against the fake Frame over real sockets."""
from __future__ import annotations

import io
from ipaddress import ip_address
from pathlib import Path
from typing import Any

import pytest
from homeassistant.config_entries import SOURCE_USER, SOURCE_ZEROCONF, ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from PIL import Image
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.framedeck.art import gallery as gallery_mod
from custom_components.framedeck.const import CONF_MAC, CONF_TOKEN, CONF_USE_TLS, DOMAIN
from custom_components.framedeck.frame import tv as tv_mod

from conftest import picture
from fake_tv import FakeFrame

PLAYER = "media_player.salon"


@pytest.fixture(autouse=True)
def _ha(enable_custom_integrations, socket_enabled, monkeypatch):
    """Custom integrations on, sockets on (the fake TV is a real server), and no waiting for a real TV's pace."""
    real_init = tv_mod.FrameTV.__init__

    def quick_init(self, *a, **k):
        real_init(self, *a, **k)
        self.art_mode_settle = 0.05
        self.verify_delay = 0.05
        self.rotation_timeout = 1.0

    monkeypatch.setattr(tv_mod.FrameTV, "__init__", quick_init)


def entry_for(fake, **options: Any) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN, title="Salon", unique_id="aa:bb:cc:dd:ee:ff", options=options,
        data={CONF_HOST: "127.0.0.1", CONF_PORT: fake.port, CONF_NAME: "Salon", CONF_TOKEN: fake.token,
              CONF_MAC: fake.mac, CONF_USE_TLS: False})


async def setup(hass: HomeAssistant, fake, **options: Any) -> MockConfigEntry:
    entry = entry_for(fake, **options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


async def call(hass: HomeAssistant, service: str, data: dict[str, Any], *, response: bool = True) -> Any:
    return await hass.services.async_call(DOMAIN, service, data, blocking=True, return_response=response)


@pytest.fixture
def photos(hass: HomeAssistant, tmp_path: Path) -> Path:
    """A folder Home Assistant may read, holding a few pictures of different shapes."""
    hass.config.allowlist_external_dirs = {str(tmp_path)}
    (tmp_path / "wide.jpg").write_bytes(picture((3840, 2160), (30, 90, 160)))
    (tmp_path / "tall.jpg").write_bytes(picture((1500, 2000), (160, 60, 40)))
    (tmp_path / "small.jpg").write_bytes(picture((640, 360), (40, 140, 60)))
    (tmp_path / "notes.txt").write_text("not a picture")
    return tmp_path


def last_upload(fake) -> Image.Image:
    return Image.open(io.BytesIO(fake.uploads_received[-1]["data"]))


# ------------------------------------------------------------------------------------------- adding a TV
async def test_add_a_tv_by_address_and_accept_on_the_tv(hass: HomeAssistant, fake):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: f"127.0.0.1:{fake.port}"})
    assert result["type"] is FlowResultType.SHOW_PROGRESS and result["progress_action"] == "waiting_for_tv"
    await hass.async_block_till_done()
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Salon"
    data = result["data"]
    assert data[CONF_TOKEN] == fake.token and data[CONF_MAC] == fake.mac and data[CONF_PORT] == fake.port
    assert data[CONF_USE_TLS] is False
    assert result["result"].unique_id == "aa:bb:cc:dd:ee:ff"
    await hass.async_block_till_done()


async def test_wrong_address_and_tv_that_is_not_a_frame(hass: HomeAssistant, fake):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: "127.0.0.1:9"})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "cannot_connect"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: "  "})
    assert result["errors"] == {"base": "invalid_host"}
    fake.frame = False
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: f"127.0.0.1:{fake.port}"})
    assert result["errors"] == {"base": "not_frame"}


async def test_declined_on_the_tv_then_accepted(hass: HomeAssistant, fake):
    fake.require_token = fake.decline_pairing = True
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: f"127.0.0.1:{fake.port}"})
    await hass.async_block_till_done()
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "pair_failed"
    assert result["errors"] == {"base": "declined"}
    fake.decline_pairing = False
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_the_same_tv_is_not_added_twice(hass: HomeAssistant, fake):
    await setup(hass, fake)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: f"127.0.0.1:{fake.port}"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"


async def test_discovery_ignores_what_is_not_a_frame(hass: HomeAssistant):
    """A discovered address where no Frame answers is dropped silently: nothing is offered to the user."""
    info = ZeroconfServiceInfo(ip_address=ip_address("127.0.0.1"), ip_addresses=[],
                               port=7000, hostname="tv.local.", type="_airplay._tcp.local.", name="TV",
                               properties={"manufacturer": "Samsung Electronics"})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_ZEROCONF}, data=info)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "cannot_connect"


async def test_the_tv_forgot_home_assistant_then_allows_it_again(hass: HomeAssistant, fake):
    entry = await setup(hass, fake)
    fake.token = "tok-new"                    # as after "remove device" on the TV: a new token is handed out
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert entry.data[CONF_TOKEN] == "tok-new" and entry.state is ConfigEntryState.LOADED


# ------------------------------------------------------------------------------------------- entities
async def test_entities_reflect_the_tv(hass: HomeAssistant, fake):
    fake.current = "MY_F0002"
    await setup(hass, fake)
    player = hass.states.get(PLAYER)
    assert player.state == "on"
    assert player.attributes["art_mode"] is True and player.attributes["content_id"] == "MY_F0002"
    assert player.attributes["artworks"] == 6 and player.attributes["screen"] == "3840x2160"
    assert hass.states.get("switch.salon_art_mode").state == "on"
    assert hass.states.get("number.salon_art_mode_brightness").state == "5"
    assert hass.states.get("select.salon_slideshow").state == "off"
    assert hass.states.get("sensor.salon_stored_artworks").state == "6"
    assert hass.states.get("sensor.salon_artwork_on_screen").state == "MY_F0002"
    assert hass.states.get("image.salon_artwork") is not None
    ids = {e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), next(iter(
        hass.config_entries.async_entries(DOMAIN))).entry_id)}
    assert {"button.salon_next_artwork", "button.salon_previous_artwork", "button.salon_random_artwork",
            "switch.salon_slideshow_shuffle"} <= ids


async def test_controls_reach_the_tv(hass: HomeAssistant, fake):
    fake.current = "MY_F0002"
    await setup(hass, fake)
    await hass.services.async_call("number", "set_value", {"entity_id": "number.salon_art_mode_brightness", "value": 8},
                                   blocking=True)
    assert fake.brightness == 8
    await hass.services.async_call("button", "press", {"entity_id": "button.salon_next_artwork"}, blocking=True)
    assert fake.current == "MY_F0003"
    await hass.services.async_call("media_player", "media_previous_track", {"entity_id": PLAYER}, blocking=True)
    assert fake.current == "MY_F0002"
    await hass.services.async_call("select", "select_option", {"entity_id": "select.salon_slideshow", "option": "h1"},
                                   blocking=True)
    assert fake.rotation["value"] == "60"
    await hass.async_block_till_done()
    assert hass.states.get("select.salon_slideshow").state == "h1"
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.salon_art_mode"}, blocking=True)
    assert fake.art_mode == "off"
    await hass.async_block_till_done()
    assert hass.states.get(PLAYER).state == "idle"            # screen on, Art Mode off: someone is watching TV
    await hass.services.async_call("media_player", "turn_on", {"entity_id": PLAYER}, blocking=True)
    assert fake.art_mode == "on"


async def test_a_tv_in_standby_is_off_and_its_settings_unavailable(hass: HomeAssistant, fake):
    entry = await setup(hass, fake)
    fake.power = "standby"
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(PLAYER).state == "off"
    assert hass.states.get("switch.salon_art_mode").state == "off"
    assert hass.states.get("number.salon_art_mode_brightness").state == "unavailable"
    assert hass.states.get("button.salon_next_artwork").state == "unavailable"


async def test_turning_the_screen_off_holds_the_power_key(hass: HomeAssistant, fake):
    await setup(hass, fake)
    await hass.services.async_call("media_player", "turn_off", {"entity_id": PLAYER}, blocking=True)
    last = fake.keys[-1]
    assert last["key"] == "KEY_POWER" and last["cmd"] == "Release" and last["held"] >= 2.0   # held, not clicked
    assert fake.power == "standby"


# ------------------------------------------------------------------------------------------- sending
async def test_send_a_picture_checks_it_prepares_it_and_shows_it(hass: HomeAssistant, fake, photos):
    await setup(hass, fake)
    res = await call(hass, "send_picture", {"entity_id": PLAYER, "source": str(photos / "tall.jpg"), "title": "Dunes"})
    r = res["results"][0]
    assert r["shown"] is True and r["reused"] is False and r["quality"] == "fair"       # 1500 x 2000 on a 4K screen
    assert r["fit"] == "fit_blur"                             # a vertical photo on a horizontal TV: shown whole
    assert fake.current == r["content_id"] and len(fake.art) == 7
    sent = last_upload(fake)
    assert sent.width / sent.height == pytest.approx(16 / 9, abs=0.01)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.salon_artwork_on_screen").state == "Dunes"
    assert hass.states.get(PLAYER).attributes["media_title"] == "Dunes"
    assert hass.states.get("sensor.salon_quality_of_the_last_picture_sent").state == "fair"


async def test_the_same_picture_is_not_sent_twice(hass: HomeAssistant, fake, photos):
    await setup(hass, fake)
    data = {"entity_id": PLAYER, "source": str(photos / "wide.jpg")}
    first = (await call(hass, "send_picture", data))["results"][0]
    fake.current = "MY_F0001"
    again = (await call(hass, "send_picture", data))["results"][0]
    assert again["reused"] is True and again["content_id"] == first["content_id"] and again["shown"] is True
    assert len(fake.uploads_received) == 1 and fake.current == first["content_id"]
    other = (await call(hass, "send_picture", {**data, "effect": "noir"}))["results"][0]
    assert other["reused"] is False and len(fake.uploads_received) == 2      # prepared another way: another picture


async def test_a_slot_keeps_only_its_latest_picture(hass: HomeAssistant, fake, photos):
    await setup(hass, fake)
    a = (await call(hass, "send_picture", {"entity_id": PLAYER, "source": str(photos / "wide.jpg"), "slot": "door"}))
    b = (await call(hass, "send_picture", {"entity_id": PLAYER, "source": str(photos / "tall.jpg"), "slot": "door"}))
    first, second = a["results"][0]["content_id"], b["results"][0]["content_id"]
    assert b["results"][0]["replaced"] == first
    assert first not in fake.art and second in fake.art and len(fake.art) == 7


async def test_minimum_quality_refuses_a_small_picture_and_sends_nothing(hass: HomeAssistant, fake, photos):
    await setup(hass, fake)
    with pytest.raises(ServiceValidationError) as err:
        await call(hass, "send_picture", {"entity_id": PLAYER, "source": str(photos / "small.jpg"), "min_quality": "good"})
    assert err.value.translation_key == "quality_too_low" and fake.uploads_received == []
    res = await call(hass, "check_picture", {"entity_id": PLAYER, "source": str(photos / "small.jpg")})
    r = res["results"][0]
    assert r["quality"] == "low" and r["sharp_fill"] == "blurry" and r["magnification_fill"] == 6.0
    assert fake.uploads_received == []                        # a check never sends


async def test_keep_the_last_n_never_touches_what_home_assistant_did_not_send(hass: HomeAssistant, fake, photos):
    await setup(hass, fake, keep_sent=2)
    for i, color in enumerate([(200, 0, 0), (0, 200, 0), (0, 0, 200), (200, 200, 0)]):
        (photos / f"p{i}.jpg").write_bytes(picture((3840, 2160), color))
        await call(hass, "send_picture", {"entity_id": PLAYER, "source": str(photos / f"p{i}.jpg")})
    ours = [u for u in fake.art if int(u[4:]) > 6]
    assert len(ours) == 2 and {f"MY_F{i:04d}" for i in range(1, 7)} <= set(fake.art)   # the six originals are intact


async def test_matte_seasonal_frame_effect_and_caption(hass: HomeAssistant, fake, photos):
    await setup(hass, fake)
    src = str(photos / "wide.jpg")
    r = (await call(hass, "send_picture", {"entity_id": PLAYER, "source": src, "matte": "shadowbox_polar"}))["results"][0]
    assert fake.art[r["content_id"]]["matte_id"] == "shadowbox_polar"
    r = (await call(hass, "send_picture", {"entity_id": PLAYER, "source": src, "frame": "christmas",
                                           "matte": "shadowbox_polar"}))["results"][0]
    assert r["matte"] == "none" and "frame christmas" in r["notes"]          # the frame replaces the TV's matte
    red, green, blue = last_upload(fake).getpixel((20, 1080))
    assert green > red and green > blue
    r = (await call(hass, "send_picture", {"entity_id": PLAYER, "source": src, "effect": "noir", "caption": True,
                                           "title": "Sea", "subtitle": "2026"}))["results"][0]
    assert {"effect noir", "caption"} <= set(r["notes"])
    px = last_upload(fake).getpixel((1920, 300))
    assert abs(px[0] - px[1]) < 6 and abs(px[1] - px[2]) < 6
    with pytest.raises(ServiceValidationError) as err:
        await call(hass, "send_picture", {"entity_id": PLAYER, "source": src, "matte": "velvet_pink"})
    assert err.value.translation_key == "unknown_matte"


async def test_sources_folder_missing_file_and_forbidden_path(hass: HomeAssistant, fake, photos):
    await setup(hass, fake)
    res = await call(hass, "send_picture", {"entity_id": PLAYER, "source": str(photos), "pick": "newest"})
    assert Path(res["source"]).suffix == ".jpg"                                # the text file is never picked
    for source, key in ((str(photos / "nope.jpg"), "source_not_found"), ("/etc/hostname", "path_not_allowed"),
                        ("/etc/no-such-file.jpg", "path_not_allowed"),      # refused the same, existing or not
                        (str(photos / "notes.txt"), "unreadable_picture"), ("sensor.temperature", "bad_source")):
        with pytest.raises(ServiceValidationError) as err:
            await call(hass, "send_picture", {"entity_id": PLAYER, "source": source})
        assert err.value.translation_key == key, source


async def test_a_folder_includes_its_sub_folders_but_not_hidden_ones(hass: HomeAssistant, fake, photos):
    await setup(hass, fake)
    for name in ("wide.jpg", "tall.jpg", "small.jpg"):
        (photos / name).unlink()
    (photos / "2024" / "summer").mkdir(parents=True)
    (photos / "2024" / "summer" / "lake.jpg").write_bytes(picture((3840, 2160), (10, 120, 200)))
    for hidden in (".trash", "@eaDir"):
        (photos / hidden).mkdir()
        (photos / hidden / "thumb.jpg").write_bytes(picture((3840, 2160), (200, 10, 10)))
    for _ in range(4):
        res = await call(hass, "send_picture", {"entity_id": PLAYER, "source": str(photos), "reuse": False})
        assert res["source"].endswith("2024/summer/lake.jpg")


async def test_with_one_tv_the_target_may_be_left_out(hass: HomeAssistant, fake, photos):
    await setup(hass, fake)
    res = await call(hass, "send_picture", {"source": str(photos / "wide.jpg")})
    assert res["results"][0]["name"] == "Salon" and res["results"][0]["shown"] is True


async def test_a_tv_can_be_designated_by_device_area_floor_or_label(hass: HomeAssistant, fake, photos):
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import floor_registry as fr
    from homeassistant.helpers import label_registry as lr

    entry = await setup(hass, fake)
    device = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)[0]
    floor = fr.async_get(hass).async_create("Ground")
    area = ar.async_get(hass).async_create("Lounge", floor_id=floor.floor_id)
    label = lr.async_get(hass).async_create("Art")
    dr.async_get(hass).async_update_device(device.id, area_id=area.id)
    er.async_get(hass).async_update_entity("switch.salon_art_mode", labels={label.label_id})
    for target in ({"device_id": device.id}, {"area_id": area.id}, {"floor_id": floor.floor_id},
                   {"label_id": label.label_id}, {"entity_id": "number.salon_art_mode_brightness"},
                   {"entity_id": "all"}):
        res = await call(hass, "list_artworks", target)
        assert res["results"][0]["name"] == "Salon", target
    for target in ({"area_id": "nowhere"}, {"entity_id": "light.kitchen"}, {"device_id": "unknown"}):
        with pytest.raises(ServiceValidationError) as err:
            await call(hass, "list_artworks", target)
        assert err.value.translation_key == "no_target", target


async def test_artwork_changed_is_announced_once_whoever_changed_it(hass: HomeAssistant, fake, photos):
    from pytest_homeassistant_custom_component.common import async_capture_events

    entry = await setup(hass, fake)
    events = async_capture_events(hass, "framedeck_artwork_changed")
    sent = async_capture_events(hass, "framedeck_picture_sent")
    c = entry.runtime_data
    start = c.data.current
    await hass.async_block_till_done()
    assert events == []                                     # where things stand at start-up is not a change

    # Home Assistant shows another picture
    other = next(a.content_id for a in c.data.library if a.content_id != start)
    await call(hass, "show_artwork", {"entity_id": PLAYER, "content_id": other})
    await c.async_refresh()
    await hass.async_block_till_done()
    assert [(e.data["previous"], e.data["content_id"]) for e in events] == [(start, other)]
    assert events[0].data["name"] == "Salon" and events[0].data["entry_id"] == entry.entry_id

    # someone changes it on the TV itself (remote, phone, the TV's slideshow)
    third = next(a.content_id for a in c.data.library if a.content_id not in (start, other))
    fake.current = third
    await c.async_refresh()
    await hass.async_block_till_done()
    assert [(e.data["previous"], e.data["content_id"]) for e in events][1:] == [(other, third)]

    # Home Assistant sends a new one: one event, with the title it was given, and "picture sent" beside it
    res = await call(hass, "send_picture", {"entity_id": PLAYER, "source": str(photos / "wide.jpg"), "title": "Dunes"})
    new_id = res["results"][0]["content_id"]
    await c.async_refresh()
    await hass.async_block_till_done()
    assert [(e.data["previous"], e.data["content_id"], e.data["title"]) for e in events][2:] == [(third, new_id, "Dunes")]
    assert [(e.data["content_id"], e.data["title"], e.data["shown"]) for e in sent] == [(new_id, "Dunes", True)]

    # nothing changed: nothing announced
    await c.async_refresh()
    await hass.async_block_till_done()
    assert len(events) == 3


# ------------------------------------------------------------------------------------------- collage and wall
async def test_collage_from_a_folder(hass: HomeAssistant, fake, photos):
    await setup(hass, fake)
    res = await call(hass, "send_collage", {"entity_id": PLAYER, "sources": [str(photos)], "layout": "triptych"})
    assert len(res["pictures"]) == 3 and res["results"][0]["shown"] is True
    assert last_upload(fake).size == (3840, 2160)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.salon_artwork_on_screen").state == "Collage"


async def test_one_picture_over_two_tvs(hass: HomeAssistant, fake, photos):
    other = FakeFrame(name="Bureau", mac="AA:BB:CC:00:00:03")
    try:
        await setup(hass, fake)
        second = MockConfigEntry(domain=DOMAIN, title="Bureau", unique_id="aa:bb:cc:00:00:03", data={
            CONF_HOST: "127.0.0.1", CONF_PORT: other.port, CONF_NAME: "Bureau", CONF_TOKEN: other.token,
            CONF_MAC: other.mac, CONF_USE_TLS: False})
        second.add_to_hass(hass)
        assert await hass.config_entries.async_setup(second.entry_id)
        await hass.async_block_till_done()
        pano = Image.new("RGB", (6000, 1687))
        pano.paste((250, 20, 20), (0, 0, 3000, 1687))
        pano.paste((20, 20, 250), (3000, 0, 6000, 1687))
        buf = io.BytesIO()
        pano.save(buf, "JPEG", quality=92)
        (photos / "pano.jpg").write_bytes(buf.getvalue())
        res = await call(hass, "send_wall", {"screens": [PLAYER, "media_player.bureau"],
                                             "source": str(photos / "pano.jpg"), "gap": 0, "focus": "center"})
        left, right = res["results"]
        assert (left["panel"], right["panel"]) == (1, 2) and left["shown"] and right["shown"]
        lp, rp = last_upload(fake).getpixel((1920, 1080)), last_upload(other).getpixel((1920, 1080))
        assert lp[0] > 200 and lp[2] < 60 and rp[2] > 200 and rp[0] < 60        # red half left, blue half right
        with pytest.raises(ServiceValidationError) as err:
            await call(hass, "send_wall", {"screens": [PLAYER, PLAYER], "source": str(photos / "pano.jpg")})
        assert err.value.translation_key == "wall_same_tv"
    finally:
        other.close()


# ------------------------------------------------------------------------------------------- gallery
def _work(ident: str, title: str, artist: str, orientation: str = "landscape", cols=("impressionists",)) -> dict:
    size = [2160, 3840] if orientation == "portrait" else [3840, 2160]
    return {"id": ident, "title": title, "artist": artist, "year": "1872", "description": {"en": f"{title} by {artist}.",
            "fr": f"{title}, par {artist}."}, "collections": list(cols), "file": f"art/{ident}.jpg",
            "thumb": f"thumbs/{ident}.webp", "orientation": orientation, "size": size}


class FakeGallery(gallery_mod.Gallery):
    """The real Gallery class, its HTTP replaced by a small catalogue and generated pictures."""

    def __init__(self) -> None:
        super().__init__(None)  # type: ignore[arg-type]
        self.root = {"base_url": gallery_mod.DEFAULT_BASE, "collections": [
            {"id": "impressionists", "name": {"en": "Impressionists", "fr": "Impressionnistes"}, "count": 2},
            {"id": "sea", "name": {"en": "The sea", "fr": "La mer"}, "count": 1}], "works": [
            _work("claude-monet-impression-sunrise", "Impression, Sunrise", "Claude Monet", cols=("impressionists", "sea")),
            _work("berthe-morisot-the-cradle", "The Cradle", "Berthe Morisot"),
            _work("gustav-klimt-the-kiss", "The Kiss", "Gustav Klimt", "portrait", ())]}
        self.fail = False
        self.downloads = 0

    async def _get(self, url: str, timeout: float) -> bytes:
        if self.fail:
            raise gallery_mod.GalleryError("HTTP 503 from downloads.apps.labwyze.com")
        if url.endswith("catalog.json"):
            import json as _json
            return _json.dumps(self.root).encode()
        self.downloads += 1
        portrait = "klimt" in url
        return picture((2160, 3840) if portrait else (3840, 2160), (150, 40, 40))


@pytest.fixture
async def gallery(hass: HomeAssistant, fake) -> FakeGallery:
    await setup(hass, fake)
    gal = FakeGallery()
    hass.data[DOMAIN]["gallery"] = gal
    return gal


async def test_gallery_artwork_is_sent_with_its_label(hass: HomeAssistant, fake, gallery):
    res = await call(hass, "send_gallery_artwork", {"entity_id": PLAYER, "query": "monet", "caption": True})
    r = res["results"][0]
    assert r["shown"] is True and r["artwork"]["key"] == "gallery:claude-monet-impression-sunrise" and "caption" in r["notes"]
    assert r["artwork"]["thumb_url"] == gallery_mod.DEFAULT_BASE + "thumbs/claude-monet-impression-sunrise.webp"
    upload = fake.uploads_received[-1]
    assert Image.open(io.BytesIO(upload["data"])).size == (3840, 2160)
    await hass.async_block_till_done()
    state = hass.states.get(PLAYER)
    assert state.attributes["media_title"] == "Impression, Sunrise"
    assert state.attributes["media_artist"] == "Claude Monet · 1872"
    # one exact work, by its key; and a collection
    r = (await call(hass, "send_gallery_artwork", {"entity_id": PLAYER, "artwork": "gallery:berthe-morisot-the-cradle"}))["results"][0]
    assert r["artwork"]["title"] == "The Cradle"
    r = (await call(hass, "send_gallery_artwork", {"entity_id": PLAYER, "collection": "sea"}))["results"][0]
    assert r["artwork"]["id"] == "claude-monet-impression-sunrise"


async def test_picture_of_the_day_is_the_apps_and_replaces_yesterdays(hass: HomeAssistant, fake, gallery):
    first = (await call(hass, "send_gallery_artwork", {"entity_id": PLAYER, "pick": "daily"}))["results"][0]
    cat = await gallery.catalog()
    assert first["artwork"]["id"] == gallery_mod.picture_of_the_day(cat.works).id   # the same as in the FrameDeck apps
    again = (await call(hass, "send_gallery_artwork", {"entity_id": PLAYER, "pick": "daily"}))["results"][0]
    assert again["reused"] is True and again["content_id"] == first["content_id"]
    assert hass.config_entries.async_entries(DOMAIN)[0].runtime_data.meta["slots"] == {
        "artwork_of_the_day": first["content_id"]}


async def test_gallery_failures_are_explained(hass: HomeAssistant, fake, gallery):
    for data, key in (({"query": "nothing"}, "gallery_nothing"), ({"artwork": "gallery:nope"}, "gallery_failed")):
        with pytest.raises(ServiceValidationError) as err:
            await call(hass, "send_gallery_artwork", {"entity_id": PLAYER, **data})
        assert err.value.translation_key == key
    res = await call(hass, "search_gallery", {"query": "monet"})
    assert [i["key"] for i in res["items"]] == ["gallery:claude-monet-impression-sunrise"] and res["total"] == 1
    assert res["collections"][0] == {"id": "impressionists", "name": "Impressionists", "count": 2}
    gallery._catalog = None
    gallery.fail = True
    with pytest.raises(ServiceValidationError) as err:
        await call(hass, "send_gallery_artwork", {"entity_id": PLAYER, "query": "monet"})
    assert "503" in err.value.translation_placeholders["detail"] and fake.uploads_received == []


async def test_the_01_museum_actions_still_run_on_the_gallery(hass: HomeAssistant, fake, gallery, monkeypatch):
    from custom_components.framedeck import services as services_mod
    warned: list[str] = []
    monkeypatch.setattr(services_mod._LOGGER, "warning", lambda msg, *a: warned.append(msg % a))
    res = await call(hass, "send_museum_artwork", {"entity_id": PLAYER, "query": "klimt", "museums": ["met"], "kind": "all"})
    assert res["results"][0]["artwork"]["id"] == "gustav-klimt-the-kiss"
    assert len(warned) == 1 and "framedeck.send_museum_artwork is now framedeck.send_gallery_artwork" in warned[0]
    res = await call(hass, "search_museums", {"query": "cradle"})
    assert res["items"][0]["title"] == "The Cradle"
    with pytest.raises(ServiceValidationError) as err:
        await call(hass, "send_museum_artwork", {"entity_id": PLAYER, "artwork": "cleveland:135382"})
    assert "museum work" in err.value.translation_placeholders["detail"]


async def test_card_browses_the_gallery(hass: HomeAssistant, fake, gallery, hass_ws_client):
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "framedeck/artgallery/browse"})
    res = (await client.receive_json())["result"]
    assert res["count"] == 3 and res["total"] == 3 and res["day"]["key"].startswith("gallery:") and not res["more"]
    assert [c["id"] for c in res["collections"]] == ["impressionists", "sea"]
    await client.send_json_auto_id({"type": "framedeck/artgallery/browse", "portrait": True, "collection": None})
    res = (await client.receive_json())["result"]
    assert res["items"][0]["orientation"] == "portrait" and res["day"]["orientation"] == "portrait"
    await client.send_json_auto_id({"type": "framedeck/artgallery/browse", "collection": "sea", "query": "", "lang": "fr"})
    res = (await client.receive_json())["result"]
    assert [i["id"] for i in res["items"]] == ["claude-monet-impression-sunrise"] and res["day"] is None
    assert res["items"][0]["description"] == "Impression, Sunrise, par Claude Monet." and res["collections"][1]["name"] == "La mer"
    gallery._catalog, gallery.fail = None, True
    await client.send_json_auto_id({"type": "framedeck/artgallery/browse"})
    err = await client.receive_json()
    assert err["success"] is False and err["error"]["code"] == "gallery_failed"


async def test_colour_tone(hass: HomeAssistant, fake):
    await setup(hass, fake)
    uid = hass.config_entries.async_entries(DOMAIN)[0].runtime_data.unique_id
    tone = er.async_get(hass).async_get_entity_id("number", DOMAIN, f"{uid}_color_temperature")
    assert tone and hass.states.get(tone).state == "0"
    await hass.services.async_call("number", "set_value", {"entity_id": tone, "value": -3}, blocking=True)
    assert fake.color_temperature == -3 and hass.states.get(tone).state == "-3"
    await hass.services.async_call("number", "set_value", {"entity_id": tone, "value": 9}, blocking=False)
    await hass.async_block_till_done()
    assert fake.color_temperature == -3      # out of range: refused by Home Assistant, never sent


# ------------------------------------------------------------------------------------------- library
async def test_show_delete_favorite_matte_and_list(hass: HomeAssistant, fake, photos):
    await setup(hass, fake)
    assert (await call(hass, "show_artwork", {"entity_id": PLAYER, "content_id": "MY_F0004"}))["results"][0]["shown"]
    assert fake.current == "MY_F0004"
    with pytest.raises(HomeAssistantError) as err:
        await call(hass, "show_artwork", {"entity_id": PLAYER, "content_id": "MY_F9999"})
    assert err.value.translation_key == "tv_gone"
    await call(hass, "set_favorite", {"entity_id": PLAYER})
    assert fake.art["MY_F0004"]["favorite"] == "yes"
    listed = (await call(hass, "list_artworks", {"entity_id": PLAYER}))["results"][0]
    assert listed["count"] == 6 and listed["current"] == "MY_F0004"
    assert next(a for a in listed["artworks"] if a["content_id"] == "MY_F0004")["favorite"] is True
    sent = (await call(hass, "send_picture", {"entity_id": PLAYER, "source": str(photos / "wide.jpg"), "show": False}))
    cid = sent["results"][0]["content_id"]
    await call(hass, "set_matte", {"entity_id": PLAYER, "content_id": cid, "matte": "modern_black"})
    assert fake.art[cid]["matte_id"] == "modern_black"
    res = (await call(hass, "delete_artworks", {"entity_id": PLAYER, "content_ids": ["MY_F0004", "MY_F0005"]}))
    assert res["results"][0] == {"name": "Salon", "entry_id": res["results"][0]["entry_id"], "deleted": ["MY_F0005"],
                                 "refused_by_tv": [], "kept_favorites": ["MY_F0004"]}
    res = await call(hass, "delete_artworks", {"entity_id": PLAYER, "sent_by_home_assistant": True})
    assert res["results"][0]["deleted"] == [cid] and len(fake.art) == 5
    with pytest.raises(ServiceValidationError):
        await call(hass, "delete_artworks", {"entity_id": PLAYER})


async def test_media_browser_shows_the_gallery_and_plays_from_it(hass: HomeAssistant, fake, gallery, hass_ws_client):
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "media_player/browse_media", "entity_id": PLAYER})
    root = (await client.receive_json())["result"]
    assert [c["title"] for c in root["children"]] == ["On this TV (6)", "FrameDeck Gallery"]
    await client.send_json_auto_id({"type": "media_player/browse_media", "entity_id": PLAYER,
                                    "media_content_type": "image", "media_content_id": "artgallery"})
    gal = (await client.receive_json())["result"]
    titles = [c["title"] for c in gal["children"]]
    assert titles[0].startswith("Picture of the day: ") and titles[1:] == ["All works (3)", "Impressionists (2)", "The sea (1)"]
    await client.send_json_auto_id({"type": "media_player/browse_media", "entity_id": PLAYER,
                                    "media_content_type": "image", "media_content_id": "collection:sea"})
    sea = (await client.receive_json())["result"]
    assert [c["media_content_id"] for c in sea["children"]] == ["gallery:claude-monet-impression-sunrise"]
    assert sea["children"][0]["thumbnail"].endswith("thumbs/claude-monet-impression-sunrise.webp")
    await client.send_json_auto_id({"type": "media_player/browse_media", "entity_id": PLAYER,
                                    "media_content_type": "image", "media_content_id": "library"})
    lib = (await client.receive_json())["result"]
    assert len(lib["children"]) == 6 and lib["children"][0]["media_content_id"] == "art:MY_F0001"
    assert lib["children"][0]["thumbnail"].startswith(
        "/api/media_player_proxy/media_player.salon/browse_media/image/art:MY_F0001?token=")
    await hass.services.async_call("media_player", "play_media", {
        "entity_id": PLAYER, "media_content_type": "image", "media_content_id": "art:MY_F0005"}, blocking=True)
    assert fake.current == "MY_F0005"
    await hass.services.async_call("media_player", "play_media", {
        "entity_id": PLAYER, "media_content_type": "image", "media_content_id": "gallery:berthe-morisot-the-cradle"}, blocking=True)
    assert len(fake.uploads_received) == 1 and fake.current == "MY_F0007"
    await client.send_json_auto_id({"type": "framedeck/gallery", "entity_id": PLAYER})
    g = (await client.receive_json())["result"]
    assert g["current"] == "MY_F0007" and len(g["artworks"]) == 7 and g["target"] == [3840, 2160]
    mine = next(a for a in g["artworks"] if a["content_id"] == "MY_F0007")
    assert mine["title"] == "The Cradle" and mine["sent_by_home_assistant"] and "authSig=" in mine["thumb"]
    assert g["color_temperature"] == 0 and g["orientation"] == "landscape" and g["entities"]["tone"]
    assert [f["id"] for f in g["frames"]][:2] == ["christmas", "festive"]


async def test_thumbnails_are_served_signed(hass: HomeAssistant, fake, hass_client_no_auth, hass_ws_client):
    await setup(hass, fake)
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "framedeck/gallery", "entity_id": PLAYER})
    art = (await ws.receive_json())["result"]["artworks"][0]
    http = await hass_client_no_auth()
    ok = await http.get(art["thumb"])
    assert ok.status == 200 and ok.headers["Content-Type"] == "image/jpeg"
    assert Image.open(io.BytesIO(await ok.read())).size == (480, 270)
    assert (await http.get(art["thumb"].split("?")[0])).status == 401          # no signature, no picture


# ------------------------------------------------------------------------------------------- housekeeping
async def test_diagnostics_hide_what_identifies_the_home(hass: HomeAssistant, fake):
    from custom_components.framedeck.diagnostics import async_get_config_entry_diagnostics

    entry = await setup(hass, fake)
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    assert fake.token not in text and fake.mac not in text and "127.0.0.1" not in text and "Salon" not in text
    assert "'artworks': 6" in text and "shadowbox" in text


async def test_unload_and_remove(hass: HomeAssistant, fake):
    entry = await setup(hass, fake)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED and hass.states.get(PLAYER).state == "unavailable"
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()


async def test_a_tv_that_is_switched_off_at_start_is_retried(hass: HomeAssistant, fake):
    entry = entry_for(fake)
    fake.close()
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
