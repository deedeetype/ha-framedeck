"""The texts: both languages complete, in step with the actions, and with what the code raises."""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest
import voluptuous as vol
import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "framedeck"


def _generator():
    spec = importlib.util.spec_from_file_location("framedeck_translations", ROOT / "scripts" / "translations.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_actions_reference_is_current():
    """docs/actions.md is written by scripts/docs.py: it may not be edited by hand, nor left behind."""
    spec = importlib.util.spec_from_file_location("framedeck_docs", ROOT / "scripts" / "docs.py")
    docs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(docs)
    assert docs.OUT.read_text(encoding="utf-8") == docs.render(), "run: python scripts/docs.py"
    assert set(docs.ANSWERS) == set(yaml.safe_load((COMPONENT / "services.yaml").read_text(encoding="utf-8")))


def _load(code: str) -> dict:
    return json.loads((COMPONENT / "translations" / f"{code}.json").read_text(encoding="utf-8"))


def _keys(tree, prefix="") -> set[str]:
    if not isinstance(tree, dict):
        return {prefix}
    return set().union(*(_keys(v, f"{prefix}/{k}") for k, v in tree.items())) if tree else {prefix}


def _leaves(tree, prefix=""):
    if isinstance(tree, dict):
        for k, v in tree.items():
            yield from _leaves(v, f"{prefix}/{k}")
    else:
        yield prefix, tree


@pytest.mark.parametrize(("index", "code"), [(0, "en"), (1, "fr")])
def test_files_on_disk_match_the_script(index, code):
    """Texts are edited in scripts/translations.py, then written by running it."""
    assert (COMPONENT / "translations" / f"{code}.json").read_text(encoding="utf-8") == _generator().render(index), (
        "run: python scripts/translations.py")


def test_french_and_english_have_the_same_entries_and_none_is_empty():
    en, fr = _load("en"), _load("fr")
    assert _keys(en) == _keys(fr)
    for code, tree in (("en", en), ("fr", fr)):
        empty = [path for path, text in _leaves(tree) if not str(text).strip()]
        assert not empty, f"{code}: {empty}"


def test_placeholders_are_the_same_in_both_languages():
    en, fr = dict(_leaves(_load("en"))), dict(_leaves(_load("fr")))
    for path, text in en.items():
        if path.startswith("/exceptions/tv_"):
            continue      # the French text may leave out {detail}, which is the TV library's English sentence
        assert set(re.findall(r"\{(\w+)\}", text)) == set(re.findall(r"\{(\w+)\}", fr[path])), path


def test_every_action_is_described_and_every_field_has_a_text():
    from custom_components.framedeck import services

    described = yaml.safe_load((COMPONENT / "services.yaml").read_text(encoding="utf-8"))
    texts = _load("en")["services"]
    icons = json.loads((COMPONENT / "icons.json").read_text(encoding="utf-8"))["services"]
    schemas = {
        services.SERVICE_SEND_PICTURE: services.SEND_PICTURE_SCHEMA, services.SERVICE_CHECK_PICTURE: services.CHECK_PICTURE_SCHEMA,
        services.SERVICE_SEND_COLLAGE: services.SEND_COLLAGE_SCHEMA, services.SERVICE_SEND_WALL: services.SEND_WALL_SCHEMA,
        services.SERVICE_SEND_GALLERY: services.SEND_GALLERY_SCHEMA, services.SERVICE_SEARCH_GALLERY: services.SEARCH_GALLERY_SCHEMA,
        services.SERVICE_SEND_MUSEUM: services.SEND_MUSEUM_SCHEMA, services.SERVICE_SEARCH_MUSEUMS: services.SEARCH_MUSEUMS_SCHEMA,
        services.SERVICE_SHOW: services.SHOW_SCHEMA, services.SERVICE_SHOW_RANDOM: services.SHOW_RANDOM_SCHEMA,
        services.SERVICE_DELETE: services.DELETE_SCHEMA, services.SERVICE_FAVORITE: services.FAVORITE_SCHEMA,
        services.SERVICE_MATTE: services.MATTE_SCHEMA, services.SERVICE_ROTATION: services.ROTATION_SCHEMA,
        services.SERVICE_LIST: services.LIST_SCHEMA,
    }
    assert set(described) == set(texts) == set(icons) == set(schemas)
    target = set(services.TARGET_KEYS)
    for name, schema in schemas.items():
        accepted = {str(k) for k in schema.schema} - target
        shown = set((described[name] or {}).get("fields") or {})
        assert shown == accepted, f"{name}: the form and the schema differ: {shown ^ accepted}"
        assert set(texts[name].get("fields", {})) == shown, f"{name}: fields without a text, or texts without a field"
        for field, spec in ((described[name] or {}).get("fields") or {}).items():
            options = (spec.get("selector", {}).get("select") or {}).get("options")
            if not options:
                continue
            key = spec["selector"]["select"]["translation_key"]
            assert set(options) <= set(_load("en")["selector"][key]["options"]), f"{name}.{field}: option without a text"
            validator = next(v for k, v in schema.schema.items() if str(k) == field)
            for option in options:      # every choice the form offers is one the action accepts
                try:
                    vol.Schema(validator)(option if not spec["selector"]["select"].get("multiple") else [option])
                except vol.Invalid as err:
                    raise AssertionError(f"{name}.{field}: the form offers {option!r}, refused: {err}") from err


def test_every_error_the_code_raises_has_a_text():
    known = set(_load("en")["exceptions"])
    used: set[str] = set()
    for path in COMPONENT.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        used |= set(re.findall(r'problem\(\s*"(\w+)"', source))
        used |= set(re.findall(r'translation_key="(\w+)"', source))
    used -= {k for k in used if (COMPONENT / "translations").exists() and k in _entity_keys()}
    assert used <= known, f"raised without a text: {sorted(used - known)}"
    assert {f"tv_{code}" for code in ("unreachable", "unauthorized", "timeout", "tv_refused", "protocol", "not_frame",
                                      "gone", "unknown")} <= known


def _entity_keys() -> set[str]:
    return {key for platform in _load("en")["entity"].values() for key in platform}


def test_every_entity_has_a_name_and_an_icon():
    icons = json.loads((COMPONENT / "icons.json").read_text(encoding="utf-8"))["entity"]
    names = _load("en")["entity"]
    assert {p: set(v) for p, v in icons.items()} == {p: set(v) for p, v in names.items()}


def test_card_and_manifest_carry_the_same_version():
    from custom_components.framedeck.const import VERSION

    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    card = (COMPONENT / "www" / "framedeck-card.js").read_text(encoding="utf-8")
    assert manifest["version"] == VERSION
    assert f'const VERSION = "{VERSION}";' in card
