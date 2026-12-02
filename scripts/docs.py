#!/usr/bin/env python3
"""Writes docs/actions.md from services.yaml and the English texts, so the reference cannot drift from the code.

    python scripts/docs.py           # write the file
    python scripts/docs.py --check   # exit 1 when the file on disk is out of date
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "framedeck"
OUT = ROOT / "docs" / "actions.md"

#: what each action answers with, written by hand: it is not described anywhere a script could read it
ANSWERS = {
    "send_picture": "`content_id`, `reused`, `shown`, `replaced`, `fit`, `matte`, `sent_width`, `sent_height`, `sent_bytes`, "
                    "`quality`, `sharpness`, `crop_loss`, `notes` and the full `report`, per TV.",
    "check_picture": "`quality`, `width`, `height`, `megapixels`, `sharp_fill`, `sharp_fit`, `crop_loss`, `bars`, "
                     "`recommended_fit`, `issues`, `meets_minimum`, per TV. Nothing is sent.",
    "send_collage": "The `pictures` used, and per TV `content_id`, `shown`, `replaced`, `sent_width`, `sent_height`, "
                    "`sent_bytes`.",
    "send_wall": "One entry per screen, in the order given, with its `panel` number, `content_id` and `shown`.",
    "send_gallery_artwork": "What `send_picture` answers, plus the `artwork` (`key`, `id`, `title`, `artist`, `year`, "
                            "`description`, `collections`, `orientation`, `width`, `height`, `thumb_url`, `license`).",
    "search_gallery": "`items` (each like the `artwork` of `send_gallery_artwork`), `total`, `more` (is there another "
                      "page), and the `collections` (`id`, `name`, `count`).",
    "send_museum_artwork": "The same as `send_gallery_artwork`, which it now runs.",
    "search_museums": "The same as `search_gallery`, which it now runs.",
    "show_artwork": "`shown`, per TV: whether the TV confirms it displays the picture.",
    "show_random": "`content_id` and `shown`, per TV.",
    "delete_artworks": "`deleted`, `refused_by_tv`, `kept_favorites`, per TV.",
    "set_favorite": "`content_id` and `favorite`, per TV.",
    "set_matte": "`content_id`, `matte` and `changed`, per TV.",
    "set_rotation": "`minutes`, `shuffle` and `confirmed_by_tv`, per TV.",
    "list_artworks": "`current`, `art_mode`, `count` and `artworks` (each with `content_id`, `title`, `subtitle`, `source`, "
                     "`favorite`, `matte`, `width`, `height`, `sent_by_home_assistant`), per TV.",
}


def _choices(selector: dict) -> str:
    kind = next(iter(selector), "")
    body = selector.get(kind) or {}
    if kind == "select":
        values = [o if isinstance(o, str) else o.get("value") for o in body.get("options") or []]
        text = ", ".join(f"`{v}`" for v in values)
        return f"one or more of {text}" if body.get("multiple") else text
    if kind == "number":
        return f"{body.get('min')} to {body.get('max')}"
    if kind == "boolean":
        return "`true` / `false`"
    if kind == "entity":
        return "entities"
    return "text"


def render() -> str:
    services = yaml.safe_load((COMPONENT / "services.yaml").read_text(encoding="utf-8"))
    texts = json.loads((COMPONENT / "translations" / "en.json").read_text(encoding="utf-8"))["services"]
    out = [
        "# Actions",
        "",
        "<!-- Written by scripts/docs.py from services.yaml and translations/en.json. Do not edit by hand. -->",
        "",
        "Every action is available in **Developer tools > Actions** and in the automation editor, with the same",
        "descriptions as below, in English and in French.",
        "",
        "Unless noted, an action takes a **target**: one or several Frame TVs, designated by any of their entities,",
        "by device, area, floor or label. Every action answers with data an automation can use",
        "(`response_variable`); the answer holds one entry per TV under `results`.",
        "",
        "| Action | What it does |",
        "|---|---|",
    ]
    for name in services:
        out.append(f"| [`framedeck.{name}`](#framedeck{name}) | {texts[name]['description']} |")
    for name, spec in services.items():
        text = texts[name]
        out += ["", f"## `framedeck.{name}`", "", f"**{text['name']}.** {text['description']}", ""]
        if not spec.get("target"):
            out += ["Takes no target.", ""]
        fields = spec.get("fields") or {}
        if fields:
            out += ["| Field | Values | Default | |", "|---|---|---|---|"]
            for field, body in fields.items():
                label = text["fields"][field]
                default = body.get("default")
                shown = "" if default is None else f"`{str(default).lower() if isinstance(default, bool) else default}`"
                required = " **(required)**" if body.get("required") else ""
                out.append(f"| `{field}`{required} | {_choices(body.get('selector') or {})} | {shown} | {label['description']} |")
            out.append("")
        out += [f"**Answers with:** {ANSWERS[name]}"]
    return "\n".join(out) + "\n"


def main() -> int:
    text = render()
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("docs/actions.md is out of date: run python scripts/docs.py")
            return 1
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
