"""Seasonal frames (Christmas, winter, Valentine's Day...), drawn around the picture.

A Frame TV only knows its own built-in mattes. A seasonal frame is therefore drawn here and sent as one
screen-sized picture, with the TV's own matte set to "none". The same code, with the same numbers, draws these
frames in the FrameDeck apps for Mac and iPhone: a picture framed from Home Assistant looks the same.

Pure Pillow, blocking. Nothing here imports Home Assistant.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFilter


def _rgb(h: int) -> tuple[int, int, int]:
    return (h >> 16) & 0xFF, (h >> 8) & 0xFF, h & 0xFF


def _round(x: float) -> float:
    """Swift's .rounded(): halves away from zero (Python's round() goes to even)."""
    return float(math.floor(x + 0.5)) if x >= 0 else -float(math.floor(-x + 0.5))


@dataclass(frozen=True)
class Sprinkle:
    motif: str          # snowflake | star | heart | dot
    color: int
    alpha: float
    weight: float


@dataclass(frozen=True)
class Theme:
    id: str
    en: str
    fr: str
    top: int
    bottom: int
    rule: int
    sprinkles: tuple[Sprinkle, ...] = field(default_factory=tuple)
    border: float = 0.12


THEMES: dict[str, Theme] = {t.id: t for t in (
    Theme("christmas", "Christmas", "Noël", 0x1F5130, 0x123821, 0xD9B45A,
          (Sprinkle("snowflake", 0xFFFFFF, 0.55, 3), Sprinkle("star", 0xE6C46A, 0.9, 1.4), Sprinkle("dot", 0xC8323C, 0.95, 1.6))),
    Theme("festive", "Festive red", "Rouge festif", 0x8F1D26, 0x5E1016, 0xE2BE62,
          (Sprinkle("star", 0xF0CF74, 0.9, 2), Sprinkle("dot", 0xFFFFFF, 0.6, 1.5))),
    Theme("snow", "Snow", "Neige", 0xF6F8FA, 0xE3EAF1, 0xA7B4C2, (Sprinkle("snowflake", 0x8FB2D3, 0.75, 1),)),
    Theme("winter", "Winter night", "Nuit d'hiver", 0x22385A, 0x14223A, 0xDCE4EC,
          (Sprinkle("snowflake", 0xFFFFFF, 0.6, 3), Sprinkle("dot", 0xFFFFFF, 0.35, 2))),
    Theme("valentine", "Valentine's Day", "Saint-Valentin", 0xF5CCD4, 0xEBA9B7, 0xFFFFFF,
          (Sprinkle("heart", 0xC2185B, 0.85, 2), Sprinkle("heart", 0xFFFFFF, 0.8, 1))),
    Theme("halloween", "Halloween", "Halloween", 0x1D1626, 0x0D0A12, 0xE8801E,
          (Sprinkle("star", 0xE8801E, 0.85, 1.5), Sprinkle("dot", 0x8E5CC4, 0.8, 1))),
    Theme("gilded", "Gilded frame", "Cadre doré", 0xC39A43, 0x7A5618, 0x3A2808, (), 0.09),
)}


def describe() -> list[dict]:
    """For the interface: id, names, the border colour (swatch)."""
    return [{"id": t.id, "en": t.en, "fr": t.fr, "swatch": f"#{t.top:06x}", "accent": f"#{t.rule:06x}"}
            for t in THEMES.values()]


class _Random:
    """32-bit LCG, the same as ThemeRandom in Swift."""

    def __init__(self, seed: int):
        self.state = seed & 0xFFFFFFFF

    def next(self) -> float:
        self.state = (self.state * 1664525 + 1013904223) & 0xFFFFFFFF
        return self.state / 4294967296.0


def layout(theme: Theme, width: int, height: int, pw: int, ph: int) -> dict:
    """-> {picture: (x, y, w, h), rule: (x, y, w, h), rule_width, shapes: [(kind, data, rgb, alpha)]} in pixels."""
    W, H = float(width), float(height)
    short = min(W, H)
    b = _round(theme.border * short)
    ow, oh = W - 2 * b, H - 2 * b
    s = min(ow / max(1, pw), oh / max(1, ph))
    pic_w, pic_h = _round(pw * s), _round(ph * s)
    px, py = _round((W - pic_w) / 2), _round((H - pic_h) / 2)
    gap = _round(0.012 * short)
    rw = max(1.0, _round(0.0035 * short))
    rule = (px - gap, py - gap, pic_w + 2 * gap, pic_h + 2 * gap)
    ko = (rule[0] - 2 * gap, rule[1] - 2 * gap, rule[2] + 4 * gap, rule[3] + 4 * gap)

    shapes: list[tuple] = []
    if theme.sprinkles:
        rng = _Random(0x5EEDF00D ^ ((width * 31 + height) & 0xFFFFFFFF))
        total = sum(sp.weight for sp in theme.sprinkles)
        cell = 0.075 * short
        cols, rows = int(math.floor(W / cell)), int(math.floor(H / cell))
        cw, ch = W / max(1, cols), H / max(1, rows)
        for row in range(rows):
            for col in range(cols):
                jx, jy, size, turn, pick, skip = (rng.next() for _ in range(6))
                if skip < 0.18:
                    continue
                r = cell * (0.16 + 0.16 * size)
                cx = (col + 0.2 + 0.6 * jx) * cw
                cy = (row + 0.2 + 0.6 * jy) * ch
                if cx - r < 0 or cy - r < 0 or cx + r > W or cy + r > H:
                    continue
                if cx + r > ko[0] and cx - r < ko[0] + ko[2] and cy + r > ko[1] and cy - r < ko[1] + ko[3]:
                    continue
                acc, chosen = 0.0, theme.sprinkles[-1]
                for sp in theme.sprinkles:
                    acc += sp.weight / total
                    if pick < acc:
                        chosen = sp
                        break
                shapes.append(_shape(chosen, cx, cy, r, turn * math.pi * 2))
    return {"picture": (px, py, pic_w, pic_h), "rule": rule, "rule_width": rw, "shapes": shapes}


def _shape(sp: Sprinkle, cx: float, cy: float, r: float, angle: float) -> tuple:
    def at(a: float, d: float) -> tuple[float, float]:
        return cx + math.cos(a) * d, cy + math.sin(a) * d

    if sp.motif == "snowflake":
        segs = []
        for k in range(6):
            a = angle + k * math.pi / 3
            segs.append(((cx, cy), at(a, r)))
            m = at(a, r * 0.55)
            for side in (-1.0, 1.0):
                bb = a + side * math.pi / 4
                segs.append((m, (m[0] + math.cos(bb) * r * 0.32, m[1] + math.sin(bb) * r * 0.32)))
        return ("lines", (segs, max(1.0, r * 0.11)), sp.color, sp.alpha)
    if sp.motif == "star":
        pts = [at(angle - math.pi / 2 + k * math.pi / 5, r if k % 2 == 0 else r * 0.45) for k in range(10)]
        return ("polygon", pts, sp.color, sp.alpha)
    if sp.motif == "heart":
        pts = []
        for k in range(36):
            t = k / 36 * 2 * math.pi
            x = 16 * math.sin(t) ** 3
            y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
            pts.append((cx + x / 17 * r, cy - (y + 2) / 17 * r))
        return ("polygon", pts, sp.color, sp.alpha)
    return ("disc", ((cx, cy), r * 0.32), sp.color, sp.alpha)


def first_point(shape: tuple) -> tuple[float, float]:
    kind, data = shape[0], shape[1]
    if kind == "polygon":
        return data[0]
    if kind == "lines":
        return data[0][0][0]
    return data[0]


def render(theme: Theme, picture: Image.Image, size: tuple[int, int]) -> Image.Image:
    """The picture (RGB, upright) inside the themed frame, on a canvas of `size` (the TV screen, 3840x2160 or 2160x3840)."""
    width, height = size
    L = layout(theme, width, height, picture.width, picture.height)
    # border: vertical gradient
    t, bt = _rgb(theme.top), _rgb(theme.bottom)
    grad = Image.linear_gradient("L").resize((width, height))
    canvas = Image.composite(Image.new("RGB", size, bt), Image.new("RGB", size, t), grad)
    # motifs, drawn on a transparent layer at 2x and reduced (smooth edges)
    ss = 2
    layer = Image.new("RGBA", (width * ss, height * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for kind, data, color, alpha in L["shapes"]:
        fill = (*_rgb(color), int(round(255 * alpha)))
        if kind == "polygon":
            d.polygon([(x * ss, y * ss) for x, y in data], fill=fill)
        elif kind == "lines":
            segs, lw = data
            w = max(1, int(round(lw * ss)))
            for (a, b2) in segs:
                d.line([(a[0] * ss, a[1] * ss), (b2[0] * ss, b2[1] * ss)], fill=fill, width=w)
                for p in (a, b2):
                    d.ellipse([p[0] * ss - w / 2, p[1] * ss - w / 2, p[0] * ss + w / 2, p[1] * ss + w / 2], fill=fill)
        else:
            (cx, cy), r = data
            d.ellipse([(cx - r) * ss, (cy - r) * ss, (cx + r) * ss, (cy + r) * ss], fill=fill)
    canvas.paste(layer.resize(size, Image.LANCZOS), (0, 0), layer.resize(size, Image.LANCZOS))
    px, py, pw, ph = (int(v) for v in L["picture"])
    # bevel: a soft shadow around the opening
    sh = Image.new("L", size, 0)
    ImageDraw.Draw(sh).rectangle([px, py, px + pw, py + ph], fill=150)
    sh = sh.filter(ImageFilter.GaussianBlur(max(2, min(size) * 0.006)))
    canvas.paste((0, 0, 0), (0, 0), sh)
    # rule
    rx, ry, rw_, rh = L["rule"]
    lw = int(L["rule_width"])
    ImageDraw.Draw(canvas).rectangle([rx, ry, rx + rw_ - 1, ry + rh - 1], outline=_rgb(theme.rule), width=lw)
    canvas.paste(picture.resize((pw, ph), Image.LANCZOS), (px, py))
    return canvas
