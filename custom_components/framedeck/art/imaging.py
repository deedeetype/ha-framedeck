"""Checking and preparing a picture for a Frame TV.

Everything a TV would otherwise do badly on its own (cropping, enlarging, odd formats, oversized files) is
measured here first, so an automation can decide: send it, send it another way, or refuse it.

Pure Pillow, blocking: call from an executor. Nothing here imports Home Assistant.
"""
from __future__ import annotations

import hashlib
import io
from dataclasses import asdict, dataclass, field
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps, ImageStat

from . import themes

try:  # HEIC/HEIF (iPhone photos): only when the optional library happens to be installed
    import pillow_heif  # type: ignore[import-not-found]

    pillow_heif.register_heif_opener()
    HEIF = True
except Exception:  # noqa: BLE001
    HEIF = False

Image.MAX_IMAGE_PIXELS = 400_000_000

TARGET_DEFAULT = (3840, 2160)
MAX_BYTES = 10 * 1024 * 1024  # conservative: the TV's real limit depends on its firmware
NATIVE_TYPES = {"JPEG": "jpg", "PNG": "png"}

#: how a picture is laid on the screen
#:   auto     the recommendation of :func:`analyze`
#:   keep     sent as it is; the TV crops or adds its matte
#:   fill     cropped to cover the whole screen
#:   fit      whole picture visible, plain bars
#:   fit_blur whole picture visible, bars filled with a blurred copy
#:   framed   whole picture, smaller, on a light mat with a soft shadow, over a dark, heavily blurred copy
#:            of itself (an album cover or a square photo shown like a framed print)
FITS = ("auto", "keep", "fill", "fit", "fit_blur", "framed")

FRAMED_HEIGHT = 0.66        # the picture, at most this share of the screen height ...
FRAMED_WIDTH = 0.80         # ... and of its width
FRAMED_MAT = 0.0225         # the mat around it, as a share of the screen height
FRAMED_PAPER = (242, 242, 240)
FRAMED_DARKEN = 0.20        # the background at least this much darker than the blurred picture,
FRAMED_BELOW = 0.75         # no lighter than this share of the picture's own brightness,
FRAMED_MAX_LIGHT = 95       # and never lighter than this (0-255): a dark cover gets a darker background
FRAMED_SATURATION = 1.35    # averaging and blurring grey the colours; this gives them back
FRAMED_GRID = 32            # colour patches kept across the background

QUALITY_ORDER = ("low", "fair", "good", "excellent")
SHARP_LEVELS = ((1.0, "sharp"), (2.0, "fine"), (3.0, "soft"))  # beyond 3x: "blurry"

MATTE_COLORS = {  # approximate, for previews only (never sent to the TV)
    "black": "#161616", "neutral": "#b9b4a9", "antique": "#d8cdb4", "warm": "#cdb89a",
    "polar": "#f1f1ee", "sand": "#d9c7a3", "seafoam": "#a9c9be", "sage": "#a5b49a",
    "burgundy": "#5b1f2b", "navy": "#1f2d4a", "apricot": "#f0b98f", "byzantine": "#6d2a57",
    "lavender": "#b8a9d0", "redorange": "#c9502c", "skyblue": "#9cc4e0", "turquoise": "#3fa7a1",
    "gray": "#8a8a8a", "grey": "#8a8a8a", "white": "#f4f4f4",
}
MATTE_MARGIN = {  # fraction of the screen height
    "modernthin": 0.05, "modern": 0.09, "modernwide": 0.14, "flexible": 0.10,
    "shadowbox": 0.11, "panoramic": 0.12, "triptych": 0.12, "mix": 0.12, "squares": 0.12,
}


class ImageError(Exception):
    """The bytes are not a picture this code can read."""


@dataclass(slots=True)
class Report:
    """What :func:`analyze` found. ``quality`` and ``sharp`` are about resolution only: they cannot tell that a
    photo is out of focus."""

    ok: bool = False
    format: str | None = None
    width: int = 0
    height: int = 0
    megapixels: float = 0.0
    size_bytes: int = 0
    target: tuple[int, int] = TARGET_DEFAULT
    quality: str | None = None            # excellent | good | fair | low
    sharp_fill: str | None = None         # sharp | fine | soft | blurry, when it covers the screen
    sharp_fit: str | None = None          # the same, when the whole picture is visible
    magnification_fill: float = 0.0       # 1.0 = one picture pixel per screen pixel; 2.0 = enlarged twice
    magnification_fit: float = 0.0
    crop_loss: float = 0.0                # share of the picture lost when it covers the screen (0..1)
    bars: float = 0.0                     # share of the screen left empty when the whole picture is visible
    orientation_mismatch: bool = False    # a vertical photo for a horizontal TV, or the reverse
    recommended_fit: str = "keep"
    issues: list[dict[str, Any]] = field(default_factory=list)
    sha256: str | None = None

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["target"] = list(self.target)
        return d

    def meets(self, minimum: str | None) -> bool:
        if not minimum or minimum not in QUALITY_ORDER:
            return True
        return self.ok and QUALITY_ORDER.index(self.quality or "low") >= QUALITY_ORDER.index(minimum)


@dataclass(slots=True)
class Prepared:
    data: bytes
    file_type: str  # jpg | png
    width: int
    height: int
    changed: bool
    notes: list[str]
    fit: str = "keep"


# --------------------------------------------------------------------------------------------- small helpers
def parse_matte(matte_id: str | None) -> tuple[str | None, str | None]:
    """``shadowbox_polar`` -> (``shadowbox``, ``polar``); ``none`` -> (None, None)."""
    if not matte_id or matte_id == "none":
        return None, None
    kind, _, colour = matte_id.partition("_")
    return kind, (colour or None)


def upright(im: Image.Image) -> Image.Image:
    try:
        return ImageOps.exif_transpose(im)
    except Exception:  # noqa: BLE001
        return im


def to_rgb(im: Image.Image, bg: tuple[int, int, int] = (255, 255, 255)) -> Image.Image:
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        base = Image.new("RGB", im.size, bg)
        base.paste(im, mask=im.split()[-1])
        return base
    return im if im.mode == "RGB" else im.convert("RGB")


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    v = value.lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    try:
        return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
    except (ValueError, IndexError):
        return 0, 0, 0


def open_image(data: bytes) -> Image.Image:
    """Decoded, upright, RGB. Raises :class:`ImageError`."""
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as e:  # noqa: BLE001
        raise ImageError(str(e)[:200] or "unreadable picture") from e
    return to_rgb(upright(im))


def crop_loss(w: int, h: int, ratio: float) -> float:
    """Share of the picture lost when it is cropped to ``ratio`` (width / height)."""
    r = w / h
    if abs(r - ratio) < 1e-6:
        return 0.0
    return 1 - (ratio / r if r > ratio else r / ratio)


def bars_fraction(w: int, h: int, ratio: float) -> float:
    """Share of the screen left empty when the picture is fitted inside ``ratio``."""
    r = w / h
    return 1 - (r / ratio if r < ratio else ratio / r)


def _level(factor: float) -> str:
    return next((name for limit, name in SHARP_LEVELS if factor <= limit + 1e-9), "blurry")


# --------------------------------------------------------------------------------------------- analysis
def analyze(data: bytes, target: tuple[int, int] = TARGET_DEFAULT, matte: str | None = "none") -> Report:
    """Measure one picture against a screen. Never raises: an unreadable file comes back with ``ok=False``."""
    rep = Report(size_bytes=len(data), target=target)

    def add(level: str, code: str, **more: Any) -> None:
        rep.issues.append({"level": level, "code": code, **more})

    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = probe.format
            animated = bool(getattr(probe, "is_animated", False))
            has_alpha = probe.mode in ("RGBA", "LA") or (probe.mode == "P" and "transparency" in probe.info)
            im = upright(probe)
            w, h = im.size
    except Exception as e:  # noqa: BLE001
        add("error", "unreadable", detail=str(e)[:200])
        return rep
    if w < 1 or h < 1:
        add("error", "unreadable", detail="empty picture")
        return rep

    tw, th = target
    ratio = tw / th
    rep.format, rep.width, rep.height = fmt, w, h
    rep.megapixels = round(w * h / 1e6, 1)
    rep.sha256 = hashlib.sha256(data).hexdigest()

    fill, fit = max(tw / w, th / h), min(tw / w, th / h)
    rep.magnification_fill, rep.magnification_fit = round(fill, 2), round(fit, 2)
    rep.sharp_fill, rep.sharp_fit = _level(fill), _level(fit)

    if w >= tw and h >= th:
        rep.quality = "excellent"
    elif w >= tw * 0.5 and h >= th * 0.5:
        rep.quality = "good"
        add("info", "below_native", have=[w, h], want=[tw, th])
    elif w >= tw / 3 and h >= th / 3:
        rep.quality = "fair"
        add("warn", "low_res", have=[w, h], want=[tw, th])
    else:
        rep.quality = "low"
        add("warn", "very_low_res", have=[w, h], want=[tw, th])

    off = abs(w / h - ratio) / ratio
    rep.crop_loss = round(crop_loss(w, h, ratio), 4)
    rep.bars = round(bars_fraction(w, h, ratio), 4)
    has_matte = matte not in (None, "", "none")
    rep.orientation_mismatch = (h > w) != (th > tw)
    if off > 0.02:
        if rep.orientation_mismatch:
            add("warn", "landscape_on_portrait_tv" if th > tw else "portrait_on_landscape_tv",
                crop_loss=rep.crop_loss, bars=rep.bars)
        elif has_matte:
            add("info", "aspect_matte", bars=rep.bars)
        else:
            add("warn", "aspect_crop", crop_loss=rep.crop_loss, ratio=round(w / h, 3))
    if fmt not in NATIVE_TYPES:
        add("info", "will_convert", format=fmt)
    if animated:
        add("warn", "animated")
    if has_alpha:
        add("info", "alpha_flatten")
    if len(data) > MAX_BYTES:
        add("info", "will_recompress", size=len(data), limit=MAX_BYTES)

    if off <= 0.02 or has_matte and not rep.orientation_mismatch:
        rep.recommended_fit = "keep"
    elif rep.orientation_mismatch:
        rep.recommended_fit = "fit_blur"
    elif rep.crop_loss <= 0.12:
        rep.recommended_fit = "fill"
    else:
        rep.recommended_fit = "fit_blur"
    rep.ok = True
    return rep


# --------------------------------------------------------------------------------------------- where to crop
def busiest_point(im: Image.Image) -> tuple[float, float]:
    """Where the detail of a picture is, as (x, y) in 0..1: the centre of its edges, on a small copy.

    This is a measure of contrast, not recognition: it finds a face against a plain wall, it does not know
    what a face is. Good enough to stop a crop from cutting the subject of most photos.
    """
    small = im.convert("L")
    small.thumbnail((128, 128), Image.BOX)
    edges = small.filter(ImageFilter.FIND_EDGES)
    w, h = edges.size
    if w < 5 or h < 5:
        return 0.5, 0.5
    px = edges.load()
    inner = edges.crop((1, 1, w - 1, h - 1))            # the outer line is the filter's own artefact
    floor = max(12, inner.getextrema()[1] * 0.25)       # ignore texture; keep what stands out in this picture
    total = sx = sy = 0.0
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            v = px[x, y]
            if v >= floor:
                total += v
                sx += v * x
                sy += v * y
    if total <= 0:
        return 0.5, 0.5
    return (sx / total + 0.5) / w, (sy / total + 0.5) / h


def resolve_focus(im: Image.Image, focus: Any) -> tuple[float, float]:
    """``center`` | ``smart`` | ``top``/``bottom``/``left``/``right`` | (x, y) in 0..1."""
    named = {"center": (0.5, 0.5), "centre": (0.5, 0.5), "top": (0.5, 0.0), "bottom": (0.5, 1.0),
             "left": (0.0, 0.5), "right": (1.0, 0.5)}
    if focus is None:
        return 0.5, 0.5
    if isinstance(focus, str):
        if focus == "smart":
            return busiest_point(im)
        return named.get(focus, (0.5, 0.5))
    try:
        x, y = float(focus[0]), float(focus[1])
    except (TypeError, ValueError, IndexError):
        return 0.5, 0.5
    return min(1.0, max(0.0, x)), min(1.0, max(0.0, y))


# --------------------------------------------------------------------------------------------- geometry
def render(im: Image.Image, target: tuple[int, int], fit: str, bg: str = "#000000",
           focus: tuple[float, float] = (0.5, 0.5)) -> Image.Image:
    """Lay an upright RGB picture on a canvas of the screen's proportions (not yet its size)."""
    tw, th = target
    ta = tw / th
    w, h = im.size
    if fit == "fill":
        cw, ch = (w, round(w / ta)) if w / h < ta else (round(h * ta), h)
        cw, ch = max(1, min(cw, w)), max(1, min(ch, h))
        fx, fy = focus
        left = max(0, min(w - cw, round(fx * w - cw / 2)))
        top = max(0, min(h - ch, round(fy * h - ch / 2)))
        return im.crop((left, top, left + cw, top + ch))
    if fit == "framed":
        return framed(im, target)
    if fit in ("fit", "fit_blur"):
        cw, ch = (w, round(w / ta)) if w / h > ta else (round(h * ta), h)   # smallest canvas that contains it
        if fit == "fit_blur":
            s = max(cw / w, ch / h)
            back = im.resize((max(cw, round(w * s)), max(ch, round(h * s))), Image.BILINEAR)
            left, top = (back.width - cw) // 2, (back.height - ch) // 2
            back = back.crop((left, top, left + cw, top + ch)).filter(ImageFilter.GaussianBlur(max(cw, ch) / 60))
            canvas = Image.blend(back, Image.new("RGB", back.size, (0, 0, 0)), 0.25)
        else:
            canvas = Image.new("RGB", (cw, ch), hex_to_rgb(bg))
        canvas.paste(im, ((cw - w) // 2, (ch - h) // 2))
        return canvas
    return im  # keep


def encode(im: Image.Image, max_bytes: int = MAX_BYTES) -> tuple[bytes, int]:
    """JPEG under the size limit; returns (bytes, quality used)."""
    q = 93
    while True:
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q, subsampling=0 if q >= 90 else 2, optimize=True)
        if buf.tell() <= max_bytes or q <= 70:
            return buf.getvalue(), q
        q -= 5


def framed(im: Image.Image, target: tuple[int, int]) -> Image.Image:
    """The picture, smaller and whole, on a light mat with a soft shadow, over a dark blurred copy of itself.

    The canvas is the screen's size, or smaller when the picture is small: a picture is never enlarged here
    (the TV does that), so a small cover gives a small canvas with the same layout.
    """
    tw, th = target
    ta = tw / th
    w, h = im.size
    ch = min(th, max(1, round(max(h / FRAMED_HEIGHT, w / (FRAMED_WIDTH * ta)))))
    cw = max(1, round(ch * ta))
    s = min(FRAMED_HEIGHT * ch / h, FRAMED_WIDTH * cw / w)
    pw, ph = max(1, round(w * s)), max(1, round(h * s))

    # Background: the middle of the picture at the screen's proportions, reduced to a few patches of colour
    # and smoothly enlarged again, so only its own colours are left, a little darker.
    bw, bh = (w, round(w / ta)) if w / h < ta else (round(h * ta), h)
    band = im.crop(((w - bw) // 2, (h - bh) // 2, (w - bw) // 2 + bw, (h - bh) // 2 + bh))
    g = FRAMED_GRID
    sw, sh = (g, max(1, round(g / ta))) if ta >= 1 else (max(1, round(g * ta)), g)
    small = band.resize((sw, sh), Image.BOX).resize((sw * 10, sh * 10), Image.BILINEAR)
    small = ImageEnhance.Color(small.filter(ImageFilter.GaussianBlur(14))).enhance(FRAMED_SATURATION)
    light_pic = ImageStat.Stat(im.convert("L").resize((64, 64))).mean[0]
    light_back = ImageStat.Stat(small.convert("L")).mean[0] or 1.0
    goal = min(FRAMED_MAX_LIGHT, FRAMED_BELOW * light_pic, (1 - FRAMED_DARKEN) * light_back)
    factor = min(1.0, max(0.12, goal / light_back))
    canvas = small.point(lambda v: round(v * factor)).resize((cw, ch), Image.BICUBIC)
    canvas = canvas.filter(ImageFilter.GaussianBlur(max(1, ch / 90)))

    x0, y0 = (cw - pw) // 2, (ch - ph) // 2
    mat = max(1, round(ch * FRAMED_MAT))
    paper = (x0 - mat, y0 - mat, x0 + pw + mat, y0 + ph + mat)
    # A soft shadow under the mat, blurred at a quarter of the size: the same look, far less work.
    q = 4
    shadow = Image.new("L", (max(1, cw // q), max(1, ch // q)), 0)
    drop = round(ch * 0.013)
    ImageDraw.Draw(shadow).rectangle([v // q for v in (paper[0], paper[1] + drop, paper[2], paper[3] + drop)],
                                     fill=150)
    shadow = shadow.filter(ImageFilter.GaussianBlur(max(1, ch * 0.023 / q))).resize((cw, ch), Image.BILINEAR)
    canvas.paste((0, 0, 0), (0, 0, cw, ch), shadow)
    draw = ImageDraw.Draw(canvas)
    draw.rectangle(paper, fill=FRAMED_PAPER)
    line = max(1, round(ch / 540))                       # a thin bevel round the opening, as on a real mat
    draw.rectangle((x0 - 2 * line, y0 - 2 * line, x0 + pw + 2 * line - 1, y0 + ph + 2 * line - 1), fill=(204, 204, 204))
    draw.rectangle((x0 - line, y0 - line, x0 + pw + line - 1, y0 + ph + line - 1), fill=(252, 252, 252))
    canvas.paste(im if (pw, ph) == (w, h) else im.resize((pw, ph), Image.LANCZOS), (x0, y0))
    return canvas


def finish(im: Image.Image, target: tuple[int, int], notes: list[str], fit: str,
           max_bytes: int = MAX_BYTES) -> Prepared:
    """Reduce to the screen's size when larger (never enlarge: the TV does that as well) and encode."""
    tw, th = target
    scale = max(tw / im.width, th / im.height)
    if scale < 1:
        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
        notes.append(f"reduced to {im.width}x{im.height}")
    data, q = encode(im, max_bytes)
    if q < 93:
        notes.append(f"jpeg quality {q}")
    return Prepared(data, "jpg", im.width, im.height, True, notes, fit)


def prepare(data: bytes, target: tuple[int, int] = TARGET_DEFAULT, fit: str = "auto", *, bg: str = "#000000",
            focus: Any = "center", matte: str | None = "none", theme: str | None = None,
            max_bytes: int = MAX_BYTES) -> Prepared:
    """Bytes ready for the TV. The file is re-encoded only when something has to change.

    ``theme``: a seasonal frame (see :mod:`themes`) drawn around the picture on a screen-sized canvas; the TV's
    own matte must then be ``none``.
    """
    if fit not in FITS:
        raise ValueError(f"unknown fit {fit!r}")
    theme_obj = themes.THEMES.get(theme) if theme else None
    if theme and theme_obj is None:
        raise ValueError(f"unknown theme {theme!r}")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = probe.format
            orientation = probe.getexif().get(0x0112, 1)
            animated = bool(getattr(probe, "is_animated", False))
            w0, h0 = probe.size
            alpha = probe.mode in ("RGBA", "LA") or (probe.mode == "P" and "transparency" in probe.info)
    except Exception as e:  # noqa: BLE001
        raise ImageError(str(e)[:200] or "unreadable picture") from e
    if fit == "auto":
        fit = analyze(data, target, matte).recommended_fit
    tw, th = target
    oversize = max(tw / w0, th / h0) < 1
    if theme_obj is None and fit == "keep" and fmt in NATIVE_TYPES and not animated and not alpha \
            and orientation in (1, None) and len(data) <= max_bytes and not oversize:
        return Prepared(data, NATIVE_TYPES[fmt], w0, h0, False, [], fit)

    im = open_image(data)
    notes: list[str] = []
    im = render(im, target, fit, bg, resolve_focus(im, focus) if fit == "fill" else (0.5, 0.5))
    if theme_obj is not None:
        im = themes.render(theme_obj, im, (tw, th))
        notes.append(f"frame {theme_obj.id}")
    return finish(im, target, notes, fit, max_bytes)


# --------------------------------------------------------------------------------------------- preview
def simulate(im: Image.Image, target: tuple[int, int], fit: str, matte: str | None = "none", *,
             bg: str = "#000000", focus: Any = "center", theme: str | None = None, edge: int = 960) -> Image.Image:
    """Roughly what the TV will show (matte or seasonal frame, crop or bars), as a small picture. A preview:
    the TV draws its own mattes, with its own colours and shadows."""
    work = im.copy()
    work.thumbnail((1600, 1600), Image.LANCZOS)
    work = render(work, target, fit, bg, resolve_focus(work, focus) if fit == "fill" else (0.5, 0.5))
    if target[1] > target[0]:
        sw, sh = round(edge * target[0] / target[1]), edge
    else:
        sw, sh = edge, round(edge * target[1] / target[0])
    kind, colour = parse_matte(matte)
    theme_obj = themes.THEMES.get(theme) if theme else None
    if theme_obj is not None:
        return themes.render(theme_obj, work, (sw, sh))
    if kind is None:
        s = max(sw / work.width, sh / work.height)
        scaled = work.resize((max(sw, round(work.width * s)), max(sh, round(work.height * s))), Image.BILINEAR)
        left, top = (scaled.width - sw) // 2, (scaled.height - sh) // 2
        return scaled.crop((left, top, left + sw, top + sh))
    canvas = Image.new("RGB", (sw, sh), hex_to_rgb(MATTE_COLORS.get((colour or "").lower(), "#e8e8e4")))
    m = round(MATTE_MARGIN.get(kind, 0.1) * sh)
    s = min((sw - 2 * m) / work.width, (sh - 2 * m) / work.height)
    fitted = work.resize((max(1, round(work.width * s)), max(1, round(work.height * s))), Image.BILINEAR)
    canvas.paste(fitted, ((sw - fitted.width) // 2, (sh - fitted.height) // 2))
    return canvas


def to_jpeg(im: Image.Image, quality: int = 84) -> bytes:
    buf = io.BytesIO()
    to_rgb(im).save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def thumbnail(data: bytes, edge: int = 640) -> bytes | None:
    """Whatever the TV (or anyone) sent -> a JPEG a browser can always display. ``None`` if it is not a picture."""
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
        if im.format == "JPEG" and im.mode == "RGB" and max(im.size) <= edge:
            return bytes(data)
        im = to_rgb(upright(im))
        im.thumbnail((edge, edge), Image.LANCZOS)
        return to_jpeg(im, 85)
    except Exception:  # noqa: BLE001
        return None


def palette(data: bytes, count: int = 3) -> list[str]:
    """The picture's main colours as hex strings, darkest first. Used to tint the dashboard card."""
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:  # noqa: BLE001
        return []
    im.thumbnail((64, 64))
    q = im.quantize(colors=max(2, count * 2), method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette() or []
    counts = sorted(q.getcolors() or [], reverse=True)[:count]
    cols = [tuple(pal[i * 3:i * 3 + 3]) for _, i in counts]
    cols.sort(key=lambda c: c[0] * 0.299 + c[1] * 0.587 + c[2] * 0.114)
    return ["#{:02x}{:02x}{:02x}".format(*c) for c in cols if len(c) == 3]
