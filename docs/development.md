# Development

## Layout

```
custom_components/framedeck/
  frame/          the TV: the art channel (protocol.py) and what is asked of it (tv.py)
  art/            pictures: checking and preparing (imaging.py), effects, collages and walls (studio.py),
                  seasonal frames (themes.py), the FrameDeck gallery (gallery.py), the whole chain (pipeline.py)
  coordinator.py  one per TV: its state, what Home Assistant sent to it, every operation
  services.py     the actions; services.yaml describes them to the interface
  sources.py      where a picture comes from: file, folder, web address, media source, camera, image entity
  config_flow.py  adding a TV, pairing, options
  api.py          what the card asks: the TV's pictures, thumbnails, the FrameDeck gallery
  www/            the dashboard card (plain JavaScript, no build step)
  translations/   written by scripts/translations.py
tests/
  fake_tv.py      a simulated Frame over real sockets
blueprints/       automation blueprints
scripts/          translations.py, docs.py
```

`frame/` and `art/` import nothing from Home Assistant. They can be read, tested and reused on their own.

## Tests

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
pytest
```

| File | What it covers |
|---|---|
| `test_frame.py` | The protocol and the TV operations, against the simulated Frame, plain and over TLS. |
| `test_art.py` | Checking, layouts, effects, collages, walls, seasonal frames. |
| `test_gallery.py` | The gallery, offline: the same answers as the iPhone for an extract of the real catalogue. |
| `test_integration.py` | The integration inside Home Assistant: setup, pairing, entities, every action, the card's API. |
| `test_translations.py` | Both languages complete and in step with the actions and the errors the code raises. |

No test needs a TV or the internet.

## The simulated Frame

`tests/fake_tv.py` speaks the art protocol the way a Frame does and reproduces what real ones do: a batch of
thumbnails refused, a command never acknowledged, a matte refused, standby. It also runs on its own:

```bash
python tests/fake_tv.py --port 8011 --name "Test Frame" --art-dir tests/fixtures/art
```

Then add a TV at `127.0.0.1:8011` in a development Home Assistant. `--help` lists its switches. The paths
under `/_test/` are test controls; a real TV has none of them.

## Texts

English and French are written together in `scripts/translations.py`, so a field shared by several actions is
worded once and the two languages cannot drift apart:

```bash
python scripts/translations.py     # writes translations/en.json and fr.json
python scripts/docs.py             # writes docs/actions.md
```

`test_translations.py` fails when either is out of date. The card carries its own short texts, at the top of
`www/framedeck-card.js`.

## Checks

```bash
ruff check .
```

Continuous integration runs the tests on the oldest and newest supported Home Assistant, Home Assistant's own
validation (hassfest) and the Marketplace/HACS validation.

## A real TV

Behaviour differs between model years and firmware versions, and the simulated Frame only knows what has been
seen so far. When a real TV does something else, the most useful report is the device diagnostics plus a debug
log of the operation. A new behaviour then becomes a switch of the simulated Frame and a test.
