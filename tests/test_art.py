"""Checking, cropping, effects, collages, seasonal frames, video wall. Pure Pillow, no Home Assistant."""
from __future__ import annotations

import io

import pytest
from PIL import Image, ImageDraw

from custom_components.framedeck.art import imaging, studio, themes

TV = (3840, 2160)
PORTRAIT_TV = (2160, 3840)


def jpeg(w: int, h: int, color=(40, 90, 160), *, quality: int = 90, fmt: str = "JPEG", mode: str = "RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, (w, h), color).save(buf, fmt, **({"quality": quality} if fmt == "JPEG" else {}))
    return buf.getvalue()


def spot(w: int, h: int, cx: float, cy: float) -> Image.Image:
    """A plain picture with one detailed patch around (cx, cy), given in 0..1."""
    im = Image.new("RGB", (w, h), (120, 120, 120))
    d = ImageDraw.Draw(im)
    x, y, r = cx * w, cy * h, min(w, h) * 0.12
    step = max(8, int(r / 5))
    for n, k in enumerate(range(0, int(r), step)):      # bold rings: a subject that stands out from a plain wall
        d.ellipse([x - r + k, y - r + k, x + r - k, y + r - k], fill=(250, 250, 250) if n % 2 else (10, 10, 10))
    return im


# ------------------------------------------------------------------------------------------- the check
def test_a_native_4k_picture_is_excellent_and_kept_as_it_is():
    data = jpeg(3840, 2160)
    rep = imaging.analyze(data, TV)
    assert rep.ok and rep.quality == "excellent" and rep.sharp_fill == "sharp"
    assert rep.crop_loss == 0 and rep.bars == 0 and rep.recommended_fit == "keep" and rep.issues == []
    out = imaging.prepare(data, TV, "auto")
    assert out.data is data and not out.changed and out.file_type == "jpg" and out.fit == "keep"


@pytest.mark.parametrize(("size", "quality", "sharp"), [
    ((7680, 4320), "excellent", "sharp"),
    ((1920, 1080), "good", "fine"),
    ((1280, 720), "fair", "soft"),
    ((640, 360), "low", "blurry"),
])
def test_quality_follows_the_resolution(size, quality, sharp):
    rep = imaging.analyze(jpeg(*size), TV)
    assert (rep.quality, rep.sharp_fill) == (quality, sharp)
    assert rep.magnification_fill == round(3840 / size[0], 2)


def test_minimum_quality_gate():
    rep = imaging.analyze(jpeg(1280, 720), TV)
    assert rep.meets(None) and rep.meets("fair") and not rep.meets("good") and not rep.meets("excellent")
    assert not imaging.analyze(b"not a picture", TV).meets("low")


def test_a_vertical_photo_on_a_horizontal_tv_is_flagged_and_gets_blurred_bars():
    rep = imaging.analyze(jpeg(3024, 4032), TV)
    assert rep.orientation_mismatch and rep.recommended_fit == "fit_blur"
    assert [i["code"] for i in rep.issues if i["level"] == "warn"] == ["portrait_on_landscape_tv"]
    assert rep.crop_loss == pytest.approx(1 - (3024 / 4032) / (16 / 9), abs=0.001)   # 58 % would be cut
    assert rep.bars == pytest.approx(rep.crop_loss, abs=0.001)
    # the same photo suits a TV hung vertically far better
    assert not imaging.analyze(jpeg(3024, 4032), PORTRAIT_TV).orientation_mismatch


def test_a_slightly_different_shape_is_cropped_a_very_different_one_is_not():
    assert imaging.analyze(jpeg(4000, 2400), TV).recommended_fit == "fill"       # 5:3, loses 6 %
    assert imaging.analyze(jpeg(4000, 3000), TV).recommended_fit == "fit_blur"   # 4:3, would lose 25 %
    assert imaging.analyze(jpeg(4000, 3000), TV, matte="shadowbox_polar").recommended_fit == "keep"  # the matte fills


def test_formats_the_tv_cannot_read_are_reported_and_converted():
    data = jpeg(3840, 2160, fmt="WEBP")
    rep = imaging.analyze(data, TV)
    assert {"level": "info", "code": "will_convert", "format": "WEBP"} in rep.issues
    out = imaging.prepare(data, TV, "keep")
    assert out.changed and out.file_type == "jpg" and Image.open(io.BytesIO(out.data)).format == "JPEG"


def test_transparency_is_flattened_on_white_and_reported():
    buf = io.BytesIO()
    Image.new("RGBA", (3840, 2160), (255, 0, 0, 0)).save(buf, "PNG")
    assert "alpha_flatten" in [i["code"] for i in imaging.analyze(buf.getvalue(), TV).issues]
    out = Image.open(io.BytesIO(imaging.prepare(buf.getvalue(), TV, "keep").data))
    assert out.mode == "RGB" and out.getpixel((10, 10))[0] > 250 and out.getpixel((10, 10))[1] > 250


def test_a_phone_photo_stored_sideways_is_turned_upright():
    im = Image.new("RGB", (400, 300), (10, 20, 30))
    exif = im.getexif()
    exif[0x0112] = 6   # "rotate 90 degrees to display"
    buf = io.BytesIO()
    im.save(buf, "JPEG", exif=exif)
    rep = imaging.analyze(buf.getvalue(), TV)
    assert (rep.width, rep.height) == (300, 400)
    out = imaging.prepare(buf.getvalue(), TV, "keep")
    assert out.changed and (out.width, out.height) == (300, 400)


def test_unreadable_bytes_never_raise_in_the_check_and_raise_cleanly_in_prepare():
    rep = imaging.analyze(b"\x00\x01 definitely not a picture", TV)
    assert not rep.ok and rep.issues[0]["code"] == "unreadable"
    with pytest.raises(imaging.ImageError):
        imaging.prepare(b"nope", TV)
    with pytest.raises(ValueError):
        imaging.prepare(jpeg(100, 100), TV, "stretch")
    with pytest.raises(ValueError):
        imaging.prepare(jpeg(100, 100), TV, theme="easter")


# ------------------------------------------------------------------------------------------- layouts
def test_fill_covers_the_screen_exactly_and_never_enlarges():
    out = imaging.prepare(jpeg(6000, 4000), TV, "fill")
    assert (out.width, out.height) == TV
    small = imaging.prepare(jpeg(1500, 1000), TV, "fill")       # too small: cropped to 16:9, not blown up
    assert small.width == 1500 and small.width / small.height == pytest.approx(16 / 9, abs=0.01)


def test_fit_keeps_the_whole_picture_with_bars():
    out = Image.open(io.BytesIO(imaging.prepare(jpeg(2000, 2000, (200, 30, 30)), TV, "fit", bg="#102030").data))
    assert out.width / out.height == pytest.approx(16 / 9, abs=0.01)
    r, g, b = out.getpixel((5, out.height // 2))
    assert abs(r - 0x10) < 8 and abs(g - 0x20) < 8 and abs(b - 0x30) < 8          # the bar, in the asked colour
    assert out.getpixel((out.width // 2, out.height // 2))[0] > 180                # the picture, in the middle


def test_fit_blur_fills_the_bars_with_the_picture_itself():
    out = Image.open(io.BytesIO(imaging.prepare(jpeg(2000, 2000, (200, 30, 30)), TV, "fit_blur").data))
    r, g, b = out.getpixel((5, out.height // 2))
    assert r > g + 60 and r > b + 60 and r < 200                                   # red, darkened: not a flat black bar


def test_framed_puts_the_picture_on_a_mat_over_a_darker_copy_of_itself():
    out = Image.open(io.BytesIO(imaging.prepare(jpeg(3000, 3000, (200, 30, 30)), TV, "framed").data))
    assert (out.width, out.height) == TV                                           # a big cover: the whole screen
    cx, cy = out.width // 2, out.height // 2
    side = round(out.height * imaging.FRAMED_HEIGHT)
    r, g, b = out.getpixel((cx, cy))
    assert r > 180 and g < 70                                                      # the picture, in the middle
    edge = cx - side // 2 - round(out.height * imaging.FRAMED_MAT) // 2
    assert min(out.getpixel((edge, cy))) > 225                                     # the light mat beside it
    br, bg, bb = out.getpixel((5, cy))
    assert br > bg + 40 and br < 200                                               # its own colour, darker


def test_framed_darkens_more_behind_a_dark_picture():
    dark = Image.open(io.BytesIO(imaging.prepare(jpeg(2000, 2000, (60, 40, 30)), TV, "framed").data))
    light = Image.open(io.BytesIO(imaging.prepare(jpeg(2000, 2000, (230, 220, 200)), TV, "framed").data))
    assert sum(dark.getpixel((5, 5))) < sum(light.getpixel((5, 5)))
    assert sum(dark.getpixel((5, 5))) < 0.85 * sum((60, 40, 30))                   # below the picture itself


def test_framed_never_enlarges_a_small_picture():
    out = Image.open(io.BytesIO(imaging.prepare(jpeg(640, 640, (30, 30, 200)), TV, "framed").data))
    assert out.height < TV[1] and out.width / out.height == pytest.approx(16 / 9, abs=0.01)
    assert out.height == pytest.approx(640 / imaging.FRAMED_HEIGHT, abs=2)        # the TV enlarges, not us


def test_framed_keeps_a_wide_picture_inside_the_screen():
    out = Image.open(io.BytesIO(imaging.prepare(jpeg(4000, 1000, (30, 160, 30)), TV, "framed").data))
    assert (out.width, out.height) == TV
    assert min(out.getpixel((round(out.width * 0.06), out.height // 2))) < 120     # background left of the mat


def test_smart_focus_keeps_the_subject_in_the_crop():
    tall = spot(1200, 3000, 0.5, 0.15)                 # the subject is near the top of a very tall photo
    fx, fy = imaging.busiest_point(tall)
    assert abs(fx - 0.5) < 0.08 and abs(fy - 0.15) < 0.08
    centred = imaging.render(tall, TV, "fill")
    smart = imaging.render(tall, TV, "fill", focus=(fx, fy))
    detail = lambda im: im.convert("L").resize((64, 36)).getextrema()  # noqa: E731
    assert detail(centred) == (120, 120)               # a centre crop shows only the plain wall
    lo, hi = detail(smart)
    assert hi - lo > 40                                # the smart crop has the subject
    assert imaging.busiest_point(Image.new("RGB", (300, 200), (9, 9, 9))) == (0.5, 0.5)   # nothing to find
    assert imaging.resolve_focus(tall, "top") == (0.5, 0.0) and imaging.resolve_focus(tall, [2, -1]) == (1.0, 0.0)


def test_an_oversized_file_is_recompressed_under_the_limit():
    noisy = Image.effect_noise((3840, 2160), 90).convert("RGB")
    buf = io.BytesIO()
    noisy.save(buf, "PNG")
    out = imaging.prepare(buf.getvalue(), TV, "keep", max_bytes=1_500_000)
    assert out.changed and any(n.startswith("jpeg quality") for n in out.notes)
    assert len(out.data) < len(buf.getvalue())


def test_previews_palette_and_thumbnails():
    im = Image.new("RGB", (2000, 1500), (30, 160, 60))
    plain = imaging.simulate(im, TV, "fill")
    assert plain.size == (960, 540)
    matted = imaging.simulate(im, TV, "keep", "shadowbox_burgundy")
    r, g, b = matted.getpixel((4, 4))
    assert r > g and r > b                                                       # the burgundy matte around it
    assert matted.getpixel((480, 270))[1] > 140                                  # the green picture inside
    assert imaging.simulate(im, PORTRAIT_TV, "fit").size == (540, 960)
    assert imaging.simulate(im, TV, "keep", theme="christmas").size == (960, 540)
    assert imaging.parse_matte("shadowbox_polar") == ("shadowbox", "polar") and imaging.parse_matte("none") == (None, None)
    thumb = imaging.thumbnail(jpeg(4000, 3000), 640)
    assert max(Image.open(io.BytesIO(thumb)).size) == 640
    assert imaging.thumbnail(b"<html>blocked</html>") is None
    pal = imaging.palette(jpeg(300, 200, (200, 40, 40)))
    assert pal and all(c.startswith("#") and len(c) == 7 for c in pal)
    assert imaging.palette(b"junk") == []


# ------------------------------------------------------------------------------------------- effects
def test_every_effect_changes_the_picture_and_keeps_its_size():
    src = Image.linear_gradient("L").resize((320, 180)).convert("RGB")
    src.paste((200, 60, 40), (40, 40, 160, 120))
    for effect in studio.EFFECTS[1:]:
        out = studio.apply({"effect": effect}, src)
        assert out.size == src.size and out.mode == "RGB" and out.tobytes() != src.tobytes(), effect
    noir = studio.apply({"effect": "noir"}, src).getpixel((100, 80))
    assert noir[0] == noir[1] == noir[2]


def test_neutral_settings_return_the_original_and_wild_values_are_clamped():
    src = Image.new("RGB", (64, 36), (90, 120, 150))
    assert studio.apply(None, src) is src and studio.apply({"effect": "mist", "strength": 0}, src) is src
    assert studio.is_neutral({}) and not studio.is_neutral({"grain": 0.3})
    p = studio.params_of({"effect": "vaporwave", "strength": 9, "brightness": -5, "contrast": 40, "grain": None})
    assert p == {"effect": "original", "strength": 1, "brightness": -0.2, "contrast": 1.3, "saturation": 1.0, "grain": 0.0}
    assert studio.apply({"grain": 0.8}, src).tobytes() != src.tobytes()


# ------------------------------------------------------------------------------------------- collage
@pytest.mark.parametrize("layout", ["pair", "featured", "grid", "triptych", "strip"])
def test_tidy_layouts_stay_on_the_canvas_and_do_not_overlap(layout):
    n = studio.CAPACITY[layout]
    cs = studio.cells(layout, n)
    assert len(cs) == n
    boxes = [(c["cx"] - c["w"] / 2, c["cy"] - c["h"] / 2, c["cx"] + c["w"] / 2, c["cy"] + c["h"] / 2) for c in cs]
    for x0, y0, x1, y1 in boxes:
        assert x0 >= 0 and y0 >= 0 and x1 <= 1 + 1e-9 and y1 <= studio.CANVAS_H + 1e-9
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert a[2] <= b[0] + 1e-9 or b[2] <= a[0] + 1e-9 or a[3] <= b[1] + 1e-9 or b[3] <= a[1] + 1e-9


def test_collage_is_screen_sized_and_each_photo_lands_in_its_cell():
    colours = [(220, 30, 30), (30, 200, 30), (30, 30, 220), (220, 220, 30)]
    out = studio.collage([Image.new("RGB", (800, 600), c) for c in colours], "grid", background="#102030")
    assert out.size == TV
    for c, cell in zip(colours, studio.cells("grid", 4), strict=True):
        assert out.getpixel((round(cell["cx"] * 3840), round(cell["cy"] * 3840))) == c
    assert out.getpixel((2, 2)) == (0x10, 0x20, 0x30)                            # the gutter, in the asked colour


def test_collage_picks_a_layout_for_the_number_of_photos_and_handles_portrait_tvs():
    assert [studio.auto_layout(n) for n in (1, 2, 3, 4, 5, 6, 9)] == ["featured", "pair", "featured", "grid", "strip", "free", "free"]
    pics = [Image.new("RGB", (600, 600), (i * 40, 100, 100)) for i in range(6)]
    assert studio.collage(pics, "auto").size == TV                               # six -> prints on a table
    tall = studio.collage(pics[:3], "triptych", size=PORTRAIT_TV)
    assert tall.size == PORTRAIT_TV
    assert studio.collage(pics[:1]).getpixel((1920, 1080)) == (0, 100, 100)
    assert studio.background_of("sage") == (140, 163, 140) and studio.background_of(1) == (242, 237, 224)
    with pytest.raises(ValueError):
        studio.collage([])


# ------------------------------------------------------------------------------------------- video wall
def _stripes(w: int, h: int, n: int) -> Image.Image:
    """n vertical stripes of distinct greys: where a panel was cut shows in its pixels."""
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for i in range(n):
        v = round(255 * i / (n - 1))
        d.rectangle([i * w / n, 0, (i + 1) * w / n, h], fill=(v, v, v))
    return im


def test_one_picture_spread_over_three_tvs():
    src = _stripes(6000, 1125, 3)                       # 16:3, exactly three 16:9 screens wide
    panels = studio.split(src, [TV, TV, TV])
    assert [p.size for p in panels] == [TV, TV, TV]
    assert [p.getpixel((1920, 1080))[0] for p in panels] == [0, 128, 255]        # left, middle, right thirds


def test_the_gap_between_tvs_hides_a_strip_of_the_picture():
    src = _stripes(7200, 1000, 72)                      # a fine ruler across the picture
    tight = studio.split(src, [TV, TV], gap=0)
    apart = studio.split(src, [TV, TV], gap=0.25)
    seam = lambda ps: ps[1].getpixel((2, 1080))[0] - ps[0].getpixel((3837, 1080))[0]  # noqa: E731
    assert seam(tight) <= 4                             # butted: the picture continues from one TV to the next
    # apart: a quarter of a screen width is "behind the wall" and skipped: 444 px of the ruler, 4.4 stripes of 3.6 grey
    assert 12 <= seam(apart) <= 20
    assert [p.size for p in studio.split(src, [TV, PORTRAIT_TV])] == [TV, PORTRAIT_TV]
    with pytest.raises(ValueError):
        studio.split(src, [])


# ------------------------------------------------------------------------------------------- caption
def test_caption_writes_a_label_in_the_asked_corner_only():
    src = Image.new("RGB", (1920, 1080), (200, 200, 200))
    out = studio.caption(src, "Water Lilies", "Claude Monet · 1906 · The Met")
    assert out is not src and out.size == src.size
    box = out.crop((0, 800, 960, 1080)).convert("L").getextrema()
    assert box[0] < 110 and box[1] > 235                # a dark, see-through plate with white text, bottom left
    assert out.crop((960, 0, 1920, 540)).getextrema() == ((200, 200), (200, 200), (200, 200))   # untouched elsewhere
    top = studio.caption(src, "x" * 400, position="top_right")
    assert top.crop((0, 540, 960, 1080)).getextrema() == ((200, 200), (200, 200), (200, 200))
    assert top.crop((0, 0, 860, 540)).getextrema() == ((200, 200), (200, 200), (200, 200))      # long text is cut: half the width at most
    assert studio.caption(src, "", "") is src


# ------------------------------------------------------------------------------------------- seasonal frames
def test_seasonal_frame_keeps_the_picture_whole_and_draws_the_border():
    pic = Image.new("RGB", (1600, 1200), (10, 200, 30))
    for size in (TV, PORTRAIT_TV):
        out = themes.render(themes.THEMES["christmas"], pic, size)
        assert out.size == size and out.mode == "RGB"
        x, y, w, h = (int(v) for v in themes.layout(themes.THEMES["christmas"], *size, 1600, 1200)["picture"])
        assert w / h == pytest.approx(1600 / 1200, abs=0.01)
        assert out.getpixel((x + w // 2, y + h // 2)) == (10, 200, 30)
        r, g, b = out.getpixel((5, size[1] // 2))
        assert g > r and g > b and g < 120              # christmas green, not the picture's green


def test_prepare_with_a_seasonal_frame_sends_a_screen_sized_picture():
    out = imaging.prepare(jpeg(2000, 1500), TV, "keep", theme="snow")
    assert (out.width, out.height) == TV and "frame snow" in out.notes and out.changed
    d = themes.describe()
    assert [t["id"] for t in d] == list(themes.THEMES) and all(t["en"] and t["fr"] for t in d)
