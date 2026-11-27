# Museums

FrameDeck offers works from three museums that publish their collections as open access:

| Museum | Key prefix | Licence of what is offered |
|---|---|---|
| [The Metropolitan Museum of Art](https://www.metmuseum.org/hubs/open-access), New York | `met:` | CC0 / public domain |
| [Cleveland Museum of Art](https://www.clevelandart.org/open-access) | `cleveland:` | CC0 |
| [Rijksmuseum](https://www.rijksmuseum.nl/en/research/conduct-research/data), Amsterdam | `rijks:` | Public domain |

No account and no API key are needed. Only works their museum marks as public domain or CC0 are offered; a
work whose status is anything else is left out, even when the museum's search returns it.

## Using them

- **On the card**: the Museums tab searches, and a tap sends the work to the TV.
- **In the media browser** of the TV's media player: Museums, then a museum, or the search field.
- **In automations**: `framedeck.send_museum_artwork` finds a work and sends it;
  `framedeck.search_museums` answers with a page of works without sending anything.

Every work has a **key**, such as `cleveland:135382`. A search gives the keys; `artwork: cleveland:135382`
sends exactly that work, today and next year.

```yaml
action: framedeck.send_museum_artwork
target:
  entity_id: media_player.living_room_frame
data:
  query: sunflowers
  museums:
    - met
    - rijks
  caption: true
```

`pick: daily` chooses the same work all day and another one tomorrow. With several TVs as target,
`same_on_all: false` gives each TV its own.

`kind` is `paintings` (the default) or `all`: prints, drawings, photographs and objects too.

A caption writes the title, the artist, the date and the museum in a corner of the picture, like the label
next to a painting.

## What to expect

- **The picture is asked at about the width of a 4K screen** when the museum can serve it. Some works only
  exist in a smaller scan: the quality sensor and the answer of the action say what was sent, and
  `min_quality` refuses what is too small.
- **Paintings are rarely the shape of a TV.** The automatic layout shows a tall painting whole on a blurred
  background rather than cutting it. `fit: fill` fills the screen instead.
- **A search can be slow the first time**, a few seconds for the Met and the Rijksmuseum, which need several
  requests per work. Results are remembered while Home Assistant runs.
- **A museum that does not answer never hides the others.** The answer of `search_museums` lists it under
  `errors`.

## What leaves your network

The museums are the only part of FrameDeck that uses the internet, and only when you use them. Home Assistant
then contacts:

| Service | Why |
|---|---|
| `collectionapi.metmuseum.org`, `images.metmuseum.org` | The Met: search, the record of a work, its image. |
| `www.wikidata.org`, `query.wikidata.org`, `commons.wikimedia.org`, `upload.wikimedia.org` | The Met's open-access images as hosted by Wikimedia, found through the Met's own Wikidata links. They are tried first, see below. |
| `openaccess-api.clevelandart.org`, `openaccess-cdn.clevelandart.org` | Cleveland: search and images. |
| `data.rijksmuseum.nl`, `id.rijksmuseum.nl`, `iiif.micr.io` | Rijksmuseum: search, the records of a work, its image. |

They receive your search words and, like any website, the address of your internet connection. FrameDeck
identifies itself with its name, its version, the address of this repository and a contact address, as
Wikimedia asks of every client. Nothing about your home, your TV or your pictures is sent.

The card loads thumbnails straight from the museums in your browser, without sending a referrer.

## How it copes

These services are free, run by museums, and change without notice. What FrameDeck does about it:

- **It is polite.** A few requests at a time, fewer still for the Met. A service that answers "forbidden" or
  "too many requests" is left alone for five minutes (longer when it asks for longer) instead of being asked
  again and again.
- **It checks what it receives.** The Met's search lets through works that are not public domain: each work
  is checked again on its own record. A download that turns out to be a web page instead of a picture is
  refused, and the next address is tried.
- **It has a second address for the Met.** The Met's image server sometimes answers apps with a bot-check page
  instead of the picture. The same open-access images are on Wikimedia Commons, linked from the Met's own
  Wikidata entries; those are used first and the Met's own address stays as the fallback.
- **One museum failing is not a failure.** The others answer; the one that failed is named.

The Art Institute of Chicago is deliberately absent: its image server refuses clients that are not web
browsers.

If a museum stops working for good, please [open an issue](https://github.com/deedeetype/ha-framedeck/issues).
The tests of this part (`tests/test_museums.py`) run offline, on recorded shapes of the museums' answers, so a
change on a museum's side is not caught by them: the live behaviour was last checked by hand on 2026-11-27.
