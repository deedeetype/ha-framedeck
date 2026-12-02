# The FrameDeck gallery

The gallery holds public-domain masterpieces already prepared for The Frame: each work is a 4K file
(3840 × 2160, or 2160 × 3840 for the vertical ones) with its title, artist, year and a short text about it
(in English; the card shows a French text where the catalogue has one), sorted into collections (Impressionists, the sea, Japan, winter...). It is the same gallery as in
the FrameDeck apps for iPhone, Mac and Android. In 0.2 it replaces the museums of 0.1.

The works come from museums' open-access programmes and are in the public domain. Labwyze prepares them once
(choosing the work, framing it for the screen, writing the text) and serves them from its content server. No
account and no key are needed.

## Where you find it

- **On the card**: the Gallery tab shows the picture of the day, the collections and a search field. Tap a
  work to read about it, then **Send to the TV**.
- **In the media browser** of the TV's media player: FrameDeck Gallery, then the picture of the day, all works,
  or a collection. The search field searches the gallery (inside a collection: that collection only).
- **In automations**: `framedeck.send_gallery_artwork` picks a work and sends it;
  `framedeck.search_gallery` answers with a page of works without sending anything.

```yaml
action: framedeck.send_gallery_artwork
target:
  entity_id: media_player.living_room_frame
data:
  pick: daily          # the picture of the day, the same as in the FrameDeck apps
  collection: impressionists
  caption: true
```

Every work has a **key**, such as `gallery:claude-monet-impression-sunrise`. A search gives the keys;
`artwork:` sends exactly that work. `query` looks in the title, artist and year first, then the collections,
then the text; every word must be found, and accents do not matter (`hokusai` finds Hokusaï). With several TVs
as target, `same_on_all: false` gives each TV its own work.

A caption writes the title, the artist and the year in a corner of the picture, like the label next to a
painting.

## The picture of the day

The picture of the day is the same for everybody on a given day, in Home Assistant and in every FrameDeck app,
and it does not come back before the whole gallery has been shown. A TV hung vertically (option **How the TV
hangs**) gets the vertical picture of the day. With a `query` or a `collection`, it is chosen among the
matching works, in the same way.

The blueprint **Artwork of the day** sends it every morning and removes yesterday's.

## What to expect

- **The pictures are already made for the screen**: nothing is cropped or enlarged. A matte, a caption or a
  seasonal frame still apply when you ask for them.
- **The catalogue is read once and kept six hours.** If the server does not answer, the last catalogue read
  keeps working; only the download of a work needs the server.
- **The 0.1 actions still work.** `framedeck.send_museum_artwork` and `framedeck.search_museums` now run the
  gallery (their `museums` and `kind` fields are ignored) and write one line in the log asking you to switch
  to the new names. A museum key from 0.1 (`cleveland:135382`) is refused with an explanation.

## What leaves your network

The gallery is the only part of FrameDeck that uses the internet, and only when you use it. Home Assistant
downloads the catalogue and the 4K files from `downloads.apps.labwyze.com`; the card loads the thumbnails from
the same address in your browser, without sending a referrer. Searches run inside Home Assistant: the server
only sees downloads of public files and, like any website, the address of your internet connection. FrameDeck
identifies itself with its name, its version and the address of this repository. Nothing about your home, your
TV or your pictures is sent.

## Tests

`tests/test_gallery.py` runs offline on an extract of 200 works of the real catalogue, and checks that the
search, the collections and the picture of the day give exactly the answers of the iPhone's code for the same
extract. `tests/test_integration.py` checks the actions, the card's requests and the media browser.
