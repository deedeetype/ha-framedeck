"""One picture, from the bytes someone gave to the bytes a TV receives.

    check -> effect -> layout on the screen -> caption -> seasonal frame -> size and weight

Pure Pillow, blocking: call from an executor. Nothing here imports Home Assistant.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from . import imaging, studio, themes


@dataclass(slots=True)
class Recipe:
    """Everything that decides what the TV will show for one picture."""

    fit: str = "auto"
    focus: Any = "smart"
    background: str = "#000000"
    matte: str = "none"
    theme: str | None = None                  # seasonal frame
    effect: dict[str, Any] = field(default_factory=dict)
    title: str = ""                           # caption: first line
    subtitle: str = ""                        # caption: second line
    caption: bool = False
    caption_position: str = "bottom_left"

    def signature(self, data: bytes, target: tuple[int, int]) -> str:
        """The same picture prepared the same way for the same screen has the same signature: it does not
        need to be sent twice."""
        h = hashlib.sha256(data)
        opts = {"fit": self.fit, "focus": self.focus, "bg": self.background, "matte": self.matte, "theme": self.theme,
                "effect": studio.params_of(self.effect) if self.effect else None,
                "caption": [self.title, self.subtitle, self.caption_position] if self.caption else None,
                "target": list(target)}
        if self.caption and (self.title.strip() or self.subtitle.strip()):
            # Rendered captions from before the bundled font must be uploaded again.
            opts["caption_renderer"] = 1
        h.update(json.dumps(opts, sort_keys=True, default=str).encode())
        return h.hexdigest()


def build(data: bytes, target: tuple[int, int], recipe: Recipe, *,
          max_bytes: int = imaging.MAX_BYTES) -> tuple[imaging.Prepared, imaging.Report]:
    """(what to send, what the check found). Raises :class:`imaging.ImageError` on an unreadable file and
    ``ValueError`` on an unknown fit or frame."""
    if recipe.fit not in imaging.FITS:
        raise ValueError(f"unknown fit {recipe.fit!r}")
    if recipe.theme and recipe.theme not in themes.THEMES:
        raise ValueError(f"unknown theme {recipe.theme!r}")
    report = imaging.analyze(data, target, recipe.matte)
    if not report.ok:
        raise imaging.ImageError(report.issues[0].get("detail") or "unreadable picture")
    fit = report.recommended_fit if recipe.fit == "auto" else recipe.fit
    with_effect = bool(recipe.effect) and not studio.is_neutral(recipe.effect)
    with_caption = recipe.caption and bool(recipe.title or recipe.subtitle)
    if not with_effect and not with_caption:
        return imaging.prepare(data, target, fit, bg=recipe.background, focus=recipe.focus, matte=recipe.matte,
                               theme=recipe.theme, max_bytes=max_bytes), report

    im = imaging.open_image(data)
    notes: list[str] = []
    if with_effect:
        im = studio.apply(recipe.effect, im)
        notes.append(f"effect {studio.params_of(recipe.effect)['effect']}")
    im = imaging.render(im, target, fit, recipe.background,
                        imaging.resolve_focus(im, recipe.focus) if fit == "fill" else (0.5, 0.5))
    if with_caption:
        im = studio.caption(im, recipe.title, recipe.subtitle, position=recipe.caption_position)
        notes.append("caption")
    if recipe.theme:
        im = themes.render(themes.THEMES[recipe.theme], im, target)
        notes.append(f"frame {recipe.theme}")
    return imaging.finish(im, target, notes, fit, max_bytes), report


def build_collage(pictures: list[bytes], target: tuple[int, int], *, layout: str = "auto", background: Any = "night",
                  gutter: float = 0.02, radius: float = 0.012, effect: dict[str, Any] | None = None,
                  max_bytes: int = imaging.MAX_BYTES) -> imaging.Prepared:
    """Several pictures on one screen-sized canvas. Unreadable ones are skipped; none readable raises."""
    images = []
    for data in pictures:
        try:
            images.append(imaging.open_image(data))
        except imaging.ImageError:
            continue
    if not images:
        raise imaging.ImageError("none of the pictures could be read")
    canvas = studio.collage(images, layout, size=target, gutter=gutter, radius=radius, background=background)
    notes = [f"collage of {min(len(images), studio.CAPACITY[layout] if layout in studio.CAPACITY else len(images))}"]
    if effect and not studio.is_neutral(effect):
        canvas = studio.apply(effect, canvas)
    return imaging.finish(canvas, target, notes, "fill", max_bytes)


def build_wall(data: bytes, targets: list[tuple[int, int]], *, gap: float = 0.0, focus: Any = "smart",
               effect: dict[str, Any] | None = None, max_bytes: int = imaging.MAX_BYTES) -> list[imaging.Prepared]:
    """One picture spread over several TVs, left to right: one prepared panel per TV."""
    im = imaging.open_image(data)
    if effect and not studio.is_neutral(effect):
        im = studio.apply(effect, im)
    # the wall's shape decides the crop, so the focus is resolved against the whole picture
    panels = studio.split(im, targets, gap=gap, focus=imaging.resolve_focus(im, focus))
    return [imaging.finish(p, t, [f"panel {i + 1}/{len(targets)}"], "fill", max_bytes)
            for i, (p, t) in enumerate(zip(panels, targets, strict=True))]
