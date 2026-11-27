"""The studio: effects, collages, captions, and one picture spread over several TVs.

The same recipes, with the same numbers, as the FrameDeck apps for Mac and iPhone. Sizes are relative to the
picture's width, so a small preview and the full-size result look alike. Everything is local: no network,
no AI model.

Pure Pillow, blocking: call from an executor. Nothing here imports Home Assistant.
"""
from __future__ import annotations

import math
import random
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from .imaging import hex_to_rgb, render

# ---------------------------------------------------------------------------------------------- effects
EFFECTS = ("original", "mist", "sunwash", "ember", "noir", "fade")
DEFAULT_STRENGTH = {"original": 0.0, "mist": 0.7, "sunwash": 0.7, "ember": 0.7, "noir": 1.0, "fade": 0.8}
NEUTRAL = {"effect": "original", "strength": None, "brightness": 0.0, "contrast": 1.0, "saturation": 1.0, "grain": 0.0}


def clamp(v: float, lo: float, hi: float) -> float:
    return min(hi, max(lo, v))


def params_of(p: dict | None) -> dict:
    """Missing or out-of-range values fall back to the neutral settings."""
    p = {**NEUTRAL, **{k: v for k, v in (p or {}).items() if v is not None}}
    effect = p["effect"] if p["effect"] in EFFECTS else "original"
    strength = DEFAULT_STRENGTH[effect] if p.get("strength") is None else float(p["strength"])
    return {"effect": effect, "strength": clamp(strength, 0, 1),
            "brightness": clamp(float(p["brightness"]), -0.2, 0.2), "contrast": clamp(float(p["contrast"]), 0.8, 1.3),
            "saturation": clamp(float(p["saturation"]), 0.4, 1.6), "grain": clamp(float(p["grain"]), 0, 1)}


def is_neutral(p: dict | None) -> bool:
    p = params_of(p)
    return (p["effect"] == "original" or p["strength"] == 0) and p["brightness"] == 0 and p["contrast"] == 1 \
        and p["saturation"] == 1 and p["grain"] == 0


def _lut(fn) -> list[int]:
    return [int(clamp(round(fn(v / 255.0) * 255), 0, 255)) for v in range(256)]


def color_controls(im: Image.Image, brightness: float = 0.0, contrast: float = 1.0, saturation: float = 1.0) -> Image.Image:
    """Saturation, then brightness (added) and contrast (around mid-grey)."""
    if saturation != 1:
        im = ImageEnhance.Color(im).enhance(saturation)
    if brightness != 0 or contrast != 1:
        lut = _lut(lambda v: (v - 0.5) * contrast + 0.5 + brightness)
        im = im.point(lut * len(im.getbands()))
    return im


def _gradient(size: tuple[int, int], c0: tuple, c1: tuple) -> tuple[Image.Image, Image.Image]:
    """Diagonal gradient from the top-left (c0) to the bottom-right (c1); colours are (r, g, b, alpha) in 0..1.
    Returns the colour image and its alpha mask. Drawn small and enlarged: a gradient has no detail to lose."""
    gw, gh = 64, max(2, round(64 * size[1] / size[0]))
    col = Image.new("RGB", (gw, gh))
    alpha = Image.new("L", (gw, gh))
    pc, pa = col.load(), alpha.load()
    for y in range(gh):
        for x in range(gw):
            t = clamp((x / (gw - 1) + y / (gh - 1)) / 2, 0, 1)
            pc[x, y] = tuple(round((c0[i] + (c1[i] - c0[i]) * t) * 255) for i in range(3))
            pa[x, y] = round((c0[3] + (c1[3] - c0[3]) * t) * 255)
    return col.resize(size, Image.BICUBIC), alpha.resize(size, Image.BICUBIC)


def _vignette(size: tuple[int, int], intensity: float = 1.0) -> Image.Image:
    """Mask of how much to keep: 255 in the middle, darker towards the corners."""
    w, h = 96, max(2, round(96 * size[1] / size[0]))
    m = Image.new("L", (w, h))
    px = m.load()
    for y in range(h):
        for x in range(w):
            d = math.hypot((x - (w - 1) / 2) / ((w - 1) / 2), (y - (h - 1) / 2) / ((h - 1) / 2)) / math.sqrt(2)
            fall = clamp((d - 0.35) / 0.65, 0, 1)
            px[x, y] = round(255 * (1 - intensity * 0.62 * fall * fall))
    return m.resize(size, Image.BICUBIC)


def style(effect: str, im: Image.Image) -> Image.Image:
    w, _h = im.size
    if effect == "mist":       # frosted glass: soft, a little bloom, lifted blacks, calmer colours
        x = im.filter(ImageFilter.GaussianBlur(w * 0.005))
        glow = ImageEnhance.Brightness(x.filter(ImageFilter.GaussianBlur(min(100, w * 0.010)))).enhance(1.05)
        x = Image.blend(x, ImageChops.screen(x, glow), 0.45)
        return color_controls(x, brightness=0.07, contrast=0.82, saturation=0.86)
    if effect == "sunwash":    # an airbrushed golden glow from one corner, in soft light
        col, alpha = _gradient(im.size, (1.0, 0.66, 0.28, 1.0), (0.96, 0.36, 0.46, 0.35))
        x = Image.composite(ImageChops.soft_light(im, col), im, alpha)
        x = ImageEnhance.Color(x).enhance(1.15)
        return color_controls(x, brightness=0.04, contrast=1.04, saturation=1.1)
    if effect == "ember":      # warm tones, deep contrast, dark edges
        x = color_controls(im, brightness=-0.02, contrast=1.18, saturation=1.18)
        r, g, b = x.split()
        r = r.point(_lut(lambda v: v * 1.12 + 0.02))
        b = b.point(_lut(lambda v: v * 0.84))
        x = Image.merge("RGB", (r, g, b))
        return Image.composite(x, Image.new("RGB", im.size, (0, 0, 0)), _vignette(im.size))
    if effect == "noir":       # the contrast of silver film
        g = ImageOps.grayscale(im).point(_lut(lambda v: 0.5 + (v - 0.5) * 1.08 - 0.06 * math.sin(2 * math.pi * v) * 0.5))
        return color_controls(Image.merge("RGB", (g, g, g)), contrast=1.12)
    if effect == "fade":       # faded blacks, the colours of an old print
        x = ImageEnhance.Color(im).enhance(0.78)
        r, g, b = x.split()
        r = r.point(_lut(lambda v: 0.08 + v * 0.88))
        g = g.point(_lut(lambda v: 0.07 + v * 0.87))
        b = b.point(_lut(lambda v: 0.10 + v * 0.80))
        return color_controls(Image.merge("RGB", (r, g, b)), brightness=0.02, saturation=0.92)
    return im


def add_grain(im: Image.Image, amount: float, seed: int = 7) -> Image.Image:
    """Film grain: monochrome noise in soft light, mixed in by ``amount``."""
    random.seed(seed)
    noise = Image.effect_noise(im.size, 64).point(_lut(lambda v: 0.5 + (v - 0.5) * 1.1))
    grained = ImageChops.soft_light(im, Image.merge("RGB", (noise, noise, noise)))
    return Image.blend(im, grained, clamp(amount * 0.9, 0, 1))


def apply(p: dict | None, im: Image.Image) -> Image.Image:
    """The picture with its effect and adjustments. The original is never changed."""
    p = params_of(p)
    out = im
    if p["effect"] != "original" and p["strength"] > 0:
        styled = style(p["effect"], im)
        out = styled if p["strength"] >= 0.999 else Image.blend(im, styled, p["strength"])
    if p["brightness"] != 0 or p["contrast"] != 1 or p["saturation"] != 1:
        out = color_controls(out, p["brightness"], p["contrast"], p["saturation"])
    if p["grain"] > 0:
        out = add_grain(out, p["grain"])
    return out


# ---------------------------------------------------------------------------------------------- collage
# A cell is centre-based, in canvas units: x, y, w and h are all fractions of the canvas WIDTH
# (so a 16:9 canvas is 1 wide and 0.5625 high).
CANVAS_H = 9 / 16
LAYOUTS = ("pair", "featured", "grid", "triptych", "strip", "free")
CAPACITY = {"pair": 2, "featured": 3, "grid": 4, "triptych": 3, "strip": 5, "free": 6}
TILTS = (-5, 3, -2, 4, -4, 2)
BACKGROUNDS = {"night": (15, 15, 20), "cream": (242, 237, 224), "stone": (153, 148, 140), "sage": (140, 163, 140),
               "terracotta": (199, 115, 84), "navy": (31, 46, 82)}


def auto_layout(count: int) -> str:
    """The layout that shows ``count`` pictures best."""
    return {1: "featured", 2: "pair", 3: "featured", 4: "grid", 5: "strip"}.get(count, "free" if count >= 6 else "featured")


def cells(layout: str, count: int, gutter: float = 0.02, canvas_h: float = CANVAS_H) -> list[dict]:
    layout = layout if layout in LAYOUTS else "featured"
    g = gutter
    n = max(1, min(count, CAPACITY[layout]))
    H = canvas_h
    inner_w, inner_h = 1 - 2 * g, H - 2 * g
    C = lambda cx, cy, w, h: {"cx": cx, "cy": cy, "w": w, "h": h}  # noqa: E731
    if layout in ("pair", "triptych", "strip"):
        cols = max(1, min(n, 2)) if layout == "pair" else n
        cw = (inner_w - (cols - 1) * g) / cols
        return [C(g + cw / 2 + i * (cw + g), H / 2, cw, inner_h) for i in range(cols)]
    if layout == "featured":
        if n == 1:
            return [C(0.5, H / 2, inner_w, inner_h)]
        big_w = inner_w * 0.62
        out = [C(g + big_w / 2, H / 2, big_w, inner_h)]
        side_w = inner_w - big_w - g
        rows = n - 1
        sh = (inner_h - (rows - 1) * g) / rows
        for r in range(rows):
            out.append(C(g + big_w + g + side_w / 2, g + sh / 2 + r * (sh + g), side_w, sh))
        return out
    if layout == "grid":
        cols = 1 if n <= 1 else 2
        rows = math.ceil(n / cols)
        cw = (inner_w - (cols - 1) * g) / cols
        ch = (inner_h - (rows - 1) * g) / rows
        out = []
        for i in range(n):
            r, c = divmod(i, cols)
            in_row = n - r * cols if r == rows - 1 else cols  # the last row, when incomplete, is centred
            offset = (cols - in_row) * (cw + g) / 2
            out.append(C(g + cw / 2 + c * (cw + g) + offset, g + ch / 2 + r * (ch + g), cw, ch))
        return out
    # free: staggered, slightly rotated, overlapping on purpose
    w = 0.30
    spots = ((0.2, 0.30), (0.52, 0.22), (0.80, 0.32), (0.30, 0.64), (0.62, 0.66), (0.86, 0.62))
    return [C(spots[i][0], spots[i][1] * H, w, w * 0.72) for i in range(n)]


def tilt(layout: str, index: int) -> float:
    return TILTS[index % len(TILTS)] if layout == "free" else 0.0


def cover_scale(iw: float, ih: float, bw: float, bh: float) -> float:
    return max(bw / iw, bh / ih)


def _rounded_mask(size: tuple[int, int], radius: float) -> Image.Image:
    """Anti-aliased rounded rectangle (drawn at 3x and reduced)."""
    k = 3
    m = Image.new("L", (size[0] * k, size[1] * k), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, m.width - 1, m.height - 1), radius=max(0, radius * k), fill=255)
    return m.resize(size, Image.LANCZOS)


def _cover_tile(src: Image.Image, bw: int, bh: int) -> Image.Image:
    """The centre of ``src`` seen through a bw x bh window."""
    iw, ih = src.size
    s = cover_scale(iw, ih, bw, bh)
    x0, y0 = clamp((iw * s - bw) / 2 / s, 0, iw), clamp((ih * s - bh) / 2 / s, 0, ih)
    box = (x0, y0, clamp(x0 + bw / s, x0 + 1e-3, iw), clamp(y0 + bh / s, y0 + 1e-3, ih))
    return src.resize((bw, bh), Image.LANCZOS, box=box)


def background_of(value: Any) -> tuple[int, int, int]:
    """A named background, an index (as in the apps), or any ``#rrggbb``."""
    if isinstance(value, int) and 0 <= value < len(BACKGROUNDS):
        return list(BACKGROUNDS.values())[value]
    if isinstance(value, str):
        if value in BACKGROUNDS:
            return BACKGROUNDS[value]
        if value.startswith("#"):
            return hex_to_rgb(value)
    return BACKGROUNDS["night"]


def collage(sources: list[Image.Image], layout: str = "auto", *, size: tuple[int, int] = (3840, 2160),
            gutter: float = 0.02, radius: float = 0.012, background: Any = "night") -> Image.Image:
    """Several pictures on one screen-sized canvas. Pictures beyond what the layout holds are left out."""
    if not sources:
        raise ValueError("a collage needs at least one picture")
    if layout in (None, "", "auto") or layout not in LAYOUTS:
        layout = auto_layout(len(sources))
    gutter, radius = clamp(float(gutter), 0, 0.05), clamp(float(radius), 0, 0.04)
    W, H = size
    canvas = Image.new("RGB", (W, H), background_of(background))
    rad = W * radius
    for i, c in enumerate(cells(layout, len(sources), gutter, H / W)):
        bw, bh = max(1, round(c["w"] * W)), max(1, round(c["h"] * W))
        tile = _cover_tile(sources[i], bw, bh)
        cx, cy = c["cx"] * W, c["cy"] * W
        if layout != "free":
            canvas.paste(tile, (round(cx - bw / 2), round(cy - bh / 2)), _rounded_mask((bw, bh), rad))
            continue
        # free: a print on a table: white edge, soft shadow, slight tilt
        edge = max(1, round(W * 0.006))
        pw, ph = bw + 2 * edge, bh + 2 * edge
        pad = round(W * 0.03)
        layer = Image.new("RGBA", (pw + 2 * pad, ph + 2 * pad), (0, 0, 0, 0))
        shadow = Image.new("L", layer.size, 0)
        shadow.paste(_rounded_mask((pw, ph), rad + edge), (pad, pad + round(W * 0.004)))
        shadow = shadow.filter(ImageFilter.GaussianBlur(W * 0.006)).point(lambda v: round(v * 0.35))
        layer.paste((0, 0, 0, 255), (0, 0), shadow)
        printed = Image.new("RGBA", (pw, ph), (255, 255, 255, 255))
        printed.paste(tile, (edge, edge), _rounded_mask((bw, bh), rad))
        layer.paste(printed, (pad, pad), _rounded_mask((pw, ph), rad + edge))
        layer = layer.rotate(-tilt("free", i), resample=Image.BICUBIC, expand=True)  # Pillow turns counter-clockwise
        canvas.paste(layer, (round(cx - layer.width / 2), round(cy - layer.height / 2)), layer)
    return canvas


# ---------------------------------------------------------------------------------------------- video wall
def split(im: Image.Image, targets: list[tuple[int, int]], *, gap: float = 0.0,
          focus: tuple[float, float] = (0.5, 0.5)) -> list[Image.Image]:
    """One picture spread over TVs hung side by side, left to right: one panel per TV.

    ``gap`` is the distance between two screens (bezels plus wall), as a fraction of one screen's width.
    That strip of the picture is left out, so a line crossing two TVs stays straight, as if the picture
    continued behind the wall. With ``gap=0`` the panels simply butt together.

    All TVs are taken to hang at the same height and to be the same physical size; each panel is sized to
    its own TV's pixels.
    """
    n = len(targets)
    if n < 1:
        raise ValueError("no TV to spread the picture on")
    gap = clamp(float(gap), 0, 0.5)
    # Work in "screen widths": every screen is 1 wide and (th/tw) high; the wall is n + (n-1)*gap wide.
    aspect_h = targets[0][1] / targets[0][0]
    wall_w = n + (n - 1) * gap
    crop = render(im, (round(wall_w * 10000), round(aspect_h * 10000)), "fill", focus=focus)
    unit = crop.width / wall_w   # picture pixels per screen width
    out = []
    for i, (tw, th) in enumerate(targets):
        left = i * (1 + gap) * unit
        box = (left, 0, min(crop.width, left + unit), crop.height)
        out.append(crop.resize((tw, th), Image.LANCZOS, box=box))
    return out


# ---------------------------------------------------------------------------------------------- caption
def _font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    try:
        return ImageFont.load_default(size=size)
    except (TypeError, OSError):  # a Pillow built without FreeType: the small bitmap font, better than nothing
        return ImageFont.load_default()


def _ellipsize(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: float) -> str:
    if draw.textlength(text, font=font) <= max_w:
        return text
    while len(text) > 1 and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def caption(im: Image.Image, title: str, subtitle: str = "", *, position: str = "bottom_left") -> Image.Image:
    """A museum-style label in a corner: the title, and a smaller second line (artist, date, museum).

    Sized from the picture's height, so it reads the same on any screen. The picture under it is darkened
    just enough for white text to stay legible on a bright painting.
    """
    title, subtitle = " ".join(str(title or "").split()), " ".join(str(subtitle or "").split())
    if not title and not subtitle:
        return im
    out = im.copy()
    W, H = out.size
    big, small = max(12, round(H * 0.026)), max(10, round(H * 0.019))
    f1, f2 = _font(big), _font(small)
    pad, margin = round(H * 0.018), round(H * 0.035)
    probe = ImageDraw.Draw(out)
    max_w = W * 0.5
    title = _ellipsize(probe, title, f1, max_w) if title else ""
    subtitle = _ellipsize(probe, subtitle, f2, max_w) if subtitle else ""
    lines = [(t, f) for t, f in ((title, f1), (subtitle, f2)) if t]
    widths = [probe.textlength(t, font=f) for t, f in lines]
    heights = [big if f is f1 else small for _, f in lines]
    gap = round(small * 0.45)
    bw = round(max(widths) + 2 * pad)
    bh = round(sum(heights) + gap * (len(lines) - 1) + 2 * pad)
    x = margin if "left" in position else W - margin - bw
    y = margin if "top" in position else H - margin - bh
    plate = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    ImageDraw.Draw(plate).rounded_rectangle((0, 0, bw - 1, bh - 1), radius=round(pad * 0.6), fill=(12, 12, 14, 150))
    out.paste(plate, (x, y), plate)
    d = ImageDraw.Draw(out)
    ty = y + pad
    for (text, font), h in zip(lines, heights, strict=True):
        d.text((x + pad, ty), text, font=font, fill=(255, 255, 255) if font is f1 else (222, 222, 226), anchor="la")
        ty += h + gap
    return out
