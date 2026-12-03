<p align="center">
  <img src="docs/images/icon.png" width="96" alt="FrameDeck">
</p>

<h1 align="center">FrameDeck for Samsung The Frame</h1>

<p align="center">
  The art on your Samsung The Frame TVs, from Home Assistant.<br>
  Local, no cloud, no account, no other app or box needed.
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=deedeetype&repository=ha-framedeck&category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open this repository in your Home Assistant"></a>
</p>

![The FrameDeck card: the pictures of a TV, the FrameDeck gallery, and sending a picture](docs/images/hero.jpg)

FrameDeck is a Home Assistant integration that does one thing: it looks after what your Frame TV displays in
Art Mode. It sends pictures and checks them first, brings a gallery of 4K masterpieces, builds collages, spreads one
picture over several TVs, and gives automations everything they need to do the same on their own.

It talks to the TV directly over your local network. Your Mac or phone can be off; nothing else has to run.

- [What you get](#what-you-get)
- [Status of this release](#status-of-this-release)
- [Install](#install)
- [Add your TV](#add-your-tv)
- [Entities](#entities)
- [Dashboard card](#dashboard-card)
- [Actions](#actions)
- [Automations](#automations)
- [Options](#options)
- [Events](#events)
- [Privacy](#privacy)
- [Limits worth knowing](#limits-worth-knowing)
- [How it compares](#how-it-compares)
- [Troubleshooting](#troubleshooting)
- [En français](#en-français)

## What you get

**A check before every picture.** A Frame is a 4K screen: a small picture looks soft on it, and a picture of
the wrong shape gets cropped. FrameDeck measures each picture against the screen (resolution, sharpness once
enlarged, how much a crop would cut) and chooses the layout that suits it. An automation can refuse anything
below the quality you set, so a blurry snapshot never ends up on the wall.

**The FrameDeck gallery.** Over a thousand public-domain masterpieces, already prepared in 4K for the Frame
(vertical ones too), each with a short text about it, sorted into collections. Search it, send one,
or let an automation put up the picture of the day every morning: the same as in the FrameDeck apps.

**Pictures from anywhere in Home Assistant.** A file, a folder (one picture is chosen), a web address, a
media source, a camera or an image entity. The doorbell camera on the TV for 45 seconds, then the painting
comes back.

**A studio for automations.** Collages of up to six pictures, five looks (mist, sunwash, ember, noir, fade),
film grain, seasonal frames drawn around the picture (Christmas, snow, Valentine's Day, Halloween, gilded),
captions.

**One picture over several TVs.** Two or three Frames side by side show one panorama, with the gap between
the screens taken into account so lines stay straight from one TV to the next.

**It keeps the TV tidy.** A picture sent to a named *slot* replaces the previous one in that slot. The same
picture is never stored twice. An optional limit deletes the oldest pictures Home Assistant sent; it never
touches a favorite, the picture on screen, the Art Store, or anything sent from your phone.

**A card, a media browser, and blueprints.** A dashboard card with the pictures on the TV, the FrameDeck
gallery, brightness and colour tone, and a send form. The TV's pictures and the gallery in Home Assistant's
media browser. Five blueprints ready to import.

**English and French**, everywhere: setup, entities, actions, errors, the card.

## Status of this release

0.2.0 replaces the museums of 0.1.0 with the FrameDeck gallery and adds the colour tone. So you know exactly what you are installing:

| | |
|---|---|
| Verified | 139 automated tests (137 on 2025.8.3), run against a simulated Frame that speaks the real protocol over real sockets and reproduces behaviours seen on real Frames from 2020 to 2026 (a refused batch of thumbnails, a command never acknowledged, a refused matte, standby). |
| Verified | The automated tests on Home Assistant 2025.8.3 and 2026.10.4 (the newest the test framework supports). In a running Home Assistant 2026.11.3: setup, the actions, the card (light and dark, English and French), each blueprint end to end. Home Assistant's own validation (hassfest). |
| Verified, live | The gallery: catalogue, thumbnails and 4K files from the published server. |
| **Not yet verified** | This integration against a physical TV. The engine underneath is the one of the FrameDeck apps for [iPhone](https://apps.apple.com/app/framedeck/id6834689596) and [Mac](https://apps.labwyze.com/app/framedeck/), which are used on real Frames, but the Home Assistant side of it is new. |

If something does not behave on your TV, please [open an issue](https://github.com/deedeetype/ha-framedeck/issues)
with the device diagnostics (they contain no address, token or name).

**TVs:** The Frame from 2020 (LS03T) onwards. Earlier models are not supported. A Samsung TV that is not a
Frame is recognised and refused at setup.

**Home Assistant:** 2025.8 or newer.

## Install

### From the Marketplace (Home Assistant 2026.11 and newer)

1. Go to **Settings > Marketplace**.
2. In the upper-right corner, select **Add from link**. (The Marketplace asks you to connect GitHub the first
   time you add a repository this way.)
3. Enter `deedeetype/ha-framedeck` and select **Add**.
4. Open **FrameDeck for Samsung The Frame** in the list and select **Install**.

### With HACS (older Home Assistant)

1. In HACS, open the menu in the upper-right corner and select **Custom repositories**.
2. Add `https://github.com/deedeetype/ha-framedeck` with the type **Integration**.
3. Search for **FrameDeck**, download it, and restart Home Assistant.

### By hand

1. Download the [latest release](https://github.com/deedeetype/ha-framedeck/releases/latest).
2. Copy the folder `custom_components/framedeck` into the `custom_components` folder of your Home Assistant
   configuration (create `custom_components` if it does not exist).
3. Restart Home Assistant.

The dashboard card is part of the integration: there is no separate resource to install.

## Add your TV

Switch the TV on and keep its remote at hand.

- If Home Assistant found the TV on the network, it shows under **Settings > Devices & services** as
  discovered: select **Add**.
- Otherwise select **Add integration**, search for **FrameDeck**, and enter the TV's IP address (on the TV:
  Settings > General > Network > Network status > IP settings).

[![Add FrameDeck to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=framedeck)

The TV then asks whether to allow **FrameDeck HA**: accept with the remote. This happens once. If you decline
or miss it, Home Assistant offers to ask again.

Repeat for each Frame. Give the TV a fixed IP address in your router so it stays reachable; if the address
changes anyway, use **Reconfigure** on the integration, there is no need to pair again.

## Entities

Each TV is one device with these entities:

| Entity | What it is |
|---|---|
| **Media player** (the TV itself) | `on`: art is displayed. `idle`: the screen is on but someone is watching TV. `off`: screen off. Turn on shows the art (and wakes the TV), turn off switches the screen off, next and previous change picture. Its media browser holds the gallery and the museums. This is the entity actions target. |
| **Image** · Artwork | The picture on screen, usable in any picture card. |
| **Switch** · Art Mode | On: the TV displays art. Off: it goes back to being a TV. |
| **Switch** · Slideshow shuffle | Whether the TV's own slideshow goes in a random order. |
| **Number** · Art Mode brightness | The brightness of Art Mode. |
| **Number** · Art Mode colour tone | The colour tone of Art Mode, from -5 (warm) to +5 (cool), on TVs that report it. |
| **Select** · Slideshow | How often the TV changes picture by itself: off, 3 or 15 minutes, 1 or 12 hours, 1 or 7 days. |
| **Buttons** | Next artwork, previous artwork, random artwork, read the library again. |
| **Sensor** · Artwork on screen | Its name, with the id, source and matte as attributes. |
| **Sensor** · Stored artworks | How many pictures the TV holds, with favorites and pictures sent by Home Assistant as attributes. |
| **Sensor** · Quality of the last picture sent | Low, fair, good or excellent, with the measurements as attributes. |

The media player also plays media: `media_player.play_media` accepts a picture stored on the TV
(`art:MY_F0012`), a work of the gallery (`gallery:claude-monet-impression-sunrise`) or any source a picture can come from.

## Dashboard card

| On this TV | Gallery | Send |
|---|---|---|
| ![On this TV](docs/images/card-gallery.jpg) | ![Gallery](docs/images/card-artgallery.jpg) | ![Send](docs/images/card-send.jpg) |

Add a card to a dashboard and search for **FrameDeck**, or in YAML:

```yaml
type: custom:framedeck-card
entity: media_player.living_room_frame
```

| Option | Default | |
|---|---|---|
| `entity` | | The TV (its media player). Required. |
| `title` | the TV's name | |
| `columns` | `4` | Columns of the gallery, 2 to 8. |
| `max_height` | `420` | Height of the gallery in pixels before it scrolls. |
| `show_settings` | `true` | Brightness, colour tone and slideshow controls. |
| `show_museums` | `true` | The Gallery tab (the option kept its 0.1 name). |
| `show_send` | `true` | The Send tab. |

The card follows your theme (light or dark) and your language. In the gallery, select a picture to show it;
the ⋯ on a picture opens favorite and delete. In Send, **Check** measures the picture before anything goes to
the TV.

## Actions

Thirteen actions (and the two 0.1 museum names, which now run the gallery), all usable from automations, scripts and **Developer tools > Actions**. Every one answers
with data (`response_variable`). The full reference, with every field, is in
**[docs/actions.md](docs/actions.md)**.

| Action | What it does |
|---|---|
| `framedeck.send_picture` | Checks a picture, lays it out for the screen and sends it. |
| `framedeck.check_picture` | Measures a picture against the screen without sending it. |
| `framedeck.send_collage` | Arranges up to six pictures on one screen-sized picture and sends it. |
| `framedeck.send_wall` | Cuts one picture into panels, one per TV hung side by side. |
| `framedeck.send_gallery_artwork` | Sends a work of the FrameDeck gallery: one by its key, a search, a collection, or the picture of the day. |
| `framedeck.search_gallery` | Answers with a page of works of the gallery and their keys, without sending anything. |
| `framedeck.show_artwork` | Puts a picture already on the TV on screen. |
| `framedeck.show_random` | Shows one of the stored pictures, other than the one on screen. |
| `framedeck.delete_artworks` | Deletes pictures from the TV. Art Store pictures are never touched. |
| `framedeck.set_favorite` | Adds a picture to the TV's favorites, or removes it. |
| `framedeck.set_matte` | Changes the matte of a stored picture. |
| `framedeck.set_rotation` | Sets how often the TV changes picture by itself. |
| `framedeck.list_artworks` | Answers with the pictures stored on the TV and the one on screen. |

A first one to try:

```yaml
action: framedeck.send_gallery_artwork
target:
  entity_id: media_player.living_room_frame
data:
  query: monet
  caption: true
```

### Where a picture can come from

The `source` of an action accepts:

| Source | Example |
|---|---|
| A file | `/media/photos/beach.jpg` |
| A folder (one picture is chosen: random, newest, oldest, or one per day) | `/media/photos` |
| A web address | `https://example.com/picture.jpg` |
| A media source | `media-source://media_source/local/photos/beach.jpg` |
| A camera or an image entity | `camera.front_door` |

Files and folders must be in a place Home Assistant is allowed to read: `/media`, `/config/www`, or a folder
listed under `allowlist_external_dirs`.

### How a picture is laid out

| `fit` | |
|---|---|
| `auto` | Chosen from the picture's shape: kept as it is when it matches the screen, cropped when little is lost, shown whole on a blurred background otherwise. |
| `fill` | Fills the screen; what does not fit is cropped. `focus: smart` keeps the part with the most detail. |
| `fit_blur` | The whole picture, on a blurred copy of itself. |
| `framed` | The whole picture, smaller, on a light mat with a soft shadow, over a dark, heavily blurred copy of itself. Made for album covers and square photos; the darker the picture, the darker the background. |
| `fit` | The whole picture, with plain bars (`background: "#101014"`). |
| `keep` | Sent as it is; the TV decides. |

## Automations

### Blueprints

Each of these has been run end to end. Import one with its button, then pick your TV.

| Blueprint | |
|---|---|
| **Artwork of the day**: the picture of the day of the gallery every morning, the same on every TV or one each. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fdeedeetype%2Fha-framedeck%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fframedeck%2Fartwork_of_the_day.yaml) |
| **A photo of yours every day**: one picture from a folder, skipping those too small for the screen. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fdeedeetype%2Fha-framedeck%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fframedeck%2Fdaily_photo.yaml) |
| **Art when someone is in the room**: art when the room is occupied, screen off when it has been empty. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fdeedeetype%2Fha-framedeck%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fframedeck%2Fpresence.yaml) |
| **Brightness that follows the room**: Art Mode brightness from a light sensor. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fdeedeetype%2Fha-framedeck%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fframedeck%2Fbrightness.yaml) |
| **Doorbell snapshot on the TV**: the camera on screen for a moment, then the picture that was there. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fdeedeetype%2Fha-framedeck%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fframedeck%2Fdoorbell_snapshot.yaml) |

### More ideas

More recipes, written out in YAML, are in **[docs/automations.md](docs/automations.md)**: a Christmas frame in
December, a collage of the week's photos, a panorama over two TVs, a notification when a picture is too small,
and a different slideshow at night.

A taste, a collage of four recent photos every Sunday:

```yaml
triggers:
  - trigger: time
    at: "09:00:00"
conditions:
  - condition: time
    weekday: [sun]
actions:
  - action: framedeck.send_collage
    target:
      entity_id: media_player.living_room_frame
    data:
      sources: /media/photos/this_week
      count: 4
      pick: newest
      layout: grid
      background: cream
      slot: weekly_collage
```

## Options

**Settings > Devices & services > FrameDeck > Configure**, per TV:

| Option | Default | |
|---|---|---|
| How the TV hangs | Horizontal | Vertical: pictures are prepared 2160 x 3840. |
| Layout | Automatic | The `fit` used when an action does not say. |
| Matte | none | The TV's own matte, as `type_colour` (for example `shadowbox_polar`). The types and colours your TV offers are listed in the device diagnostics. |
| Minimum quality | No minimum | Pictures below this level are refused. |
| Pictures to keep | 0 (never delete) | Beyond this number, the oldest pictures Home Assistant sent are deleted. Never a favorite, never the picture on screen, never a picture sent from elsewhere. |
| Gap to the next screen | 0.03 | For a picture spread over several TVs: the distance between two screens, as a fraction of one screen's width. |
| Check the TV every | 30 s | How often the TV is asked what it displays. |

## Events

For automations that react to what happens on the TV:

| Event | Fired when | Data |
|---|---|---|
| `framedeck_artwork_changed` | The picture on screen changes, whoever changed it (Home Assistant, the remote, a phone, the TV's slideshow). | `entry_id`, `name`, `previous`, `content_id`, `title`, `source`, `favorite` |
| `framedeck_picture_sent` | Home Assistant sent a picture. | `entry_id`, `name`, `content_id`, `title`, `source`, `slot`, `reused`, `shown`, `quality` |

## Privacy

- FrameDeck talks to your TV on your local network and nowhere else. There is no cloud service, no account,
  no telemetry.
- The one exception is the gallery, and only when you use it: Home Assistant then downloads the catalogue and
  the 4K files from `downloads.apps.labwyze.com`, and the card loads the thumbnails from there, without sending a
  referrer. Searches are done inside Home Assistant; the server only sees plain downloads of public files and
  the address of your internet connection, like any website. Details in [docs/gallery.md](docs/gallery.md).
- The pairing token of the TV is stored in Home Assistant's own configuration. It never appears in logs or in
  diagnostics; diagnostics also leave out the TV's address, name and the titles of your pictures.

## Limits worth knowing

- **Samsung does not document this interface.** FrameDeck uses what the TV's own phone app uses. Behaviour
  differs between model years and firmware versions, and a firmware update can change it.
- **A TV only lets a device change the matte of pictures that device sent.** Home Assistant is its own device
  for the TV, so `set_matte` works on pictures Home Assistant sent, not on those from your phone.
- **The slideshow runs on the TV**, with the intervals the TV offers. For any other rhythm, use an automation
  and `show_random`.
- **A TV in deep standby is not reachable.** Showing art wakes it with a network wake-up packet when the TV
  allows it; some models and some network setups do not.
- **Art Store pictures** are counted but never listed, modified or deleted.
- **The gallery needs the internet the first time.** Afterwards the catalogue is kept six hours and the last
  one read keeps working if the server does not answer.
- FrameDeck is not a remote control: it does not change channel, volume or source.

## How it compares

Home Assistant's built-in Samsung integration covers the TV as a TV (power, remote, source) and does not manage
the pictures of Art Mode. FrameDeck covers Art Mode only. They can be used side by side: FrameDeck pairs with
the TV under its own name, FrameDeck HA.

Other community projects cover Art Mode, with different aims:
[ha-samsungtv-smart](https://github.com/TheFab21/ha-samsungtv-smart) controls the whole TV and includes art
features; others add AI tagging or a companion device. FrameDeck's choices are narrower: art only, a check of
every picture before it is sent, collages and multi-TV pictures for automations, a gallery of 4K masterpieces with no key and no
extra hardware, and nothing to sign up for.

## Troubleshooting

**The TV does not ask to allow the connection.** It may have refused FrameDeck HA earlier. In the TV's
settings, look for External Device Manager > Device Connection Manager > Device List (the wording varies with
the model year), remove FrameDeck HA, then try again. In the same menu, check that Access Notification is not
set to Off.

**"The TV cannot be reached".** The TV must be switched on for setup, and on the same network as Home
Assistant. A TV on a guest network or behind client isolation cannot be reached.

**A picture is refused for its quality.** That is the minimum quality doing its work. Run
`framedeck.check_picture` to see the measurements, or lower the minimum in the options.

**The matte does not change.** See the limits above; some TVs also refuse some mattes for some picture shapes.
The answer of `set_matte` says whether the TV accepted.

**The gallery does not load.** Home Assistant must reach `downloads.apps.labwyze.com`; the error says what the
server answered. An automation still using `send_museum_artwork` works, and the log asks you to rename it.

**To report a problem**, download the diagnostics from the device page and attach them to an
[issue](https://github.com/deedeetype/ha-framedeck/issues). For more detail, enable debug logging on the
integration's page before reproducing the problem.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
pytest
```

The tests need no TV: `tests/fake_tv.py` is a simulated Frame, also runnable on its own to try the
integration in a development Home Assistant:

```bash
python tests/fake_tv.py --port 8011 --name "Test Frame" --art-dir tests/fixtures/art
# then add the TV at 127.0.0.1:8011
```

`custom_components/framedeck/frame` (the TV) and `custom_components/framedeck/art` (pictures, the gallery) import
nothing from Home Assistant and are tested on their own. `python scripts/translations.py` writes the English
and French texts; `python scripts/docs.py` writes `docs/actions.md`. More in
[docs/development.md](docs/development.md).

## En français

FrameDeck est une intégration Home Assistant pour l'art affiché sur les téléviseurs Samsung The Frame. Elle
envoie vos images en les vérifiant d'abord (résolution, netteté, recadrage), propose une galerie de chefs-d'œuvre du domaine
public en 4K (l'œuvre du jour, la même que dans les apps FrameDeck), compose des collages, répartit une image sur plusieurs téléviseurs, et donne aux
automatisations de quoi faire tout cela seules. Tout se passe sur votre réseau local, sans compte ni service
en ligne.

L'intégration est entièrement en français dans Home Assistant : configuration, entités, actions, messages
d'erreur et carte de tableau de bord. Cette documentation est en anglais ; l'installation tient en trois
étapes : **Paramètres > Marketplace > Ajouter depuis un lien**, saisir `deedeetype/ha-framedeck`, puis
installer et ajouter votre téléviseur.

## Credits and licence

FrameDeck is made by [Labwyze](https://apps.labwyze.com). The same engine runs in the FrameDeck apps for
[iPhone](https://apps.apple.com/app/framedeck/id6834689596) and [Mac](https://apps.labwyze.com/app/framedeck/).

The works of the gallery are in the public domain; they come from museums' open-access programmes and are
prepared for the Frame by Labwyze. The pictures in the screenshots and in the tests are CC0 works from the
Cleveland Museum of Art ([credits](tests/fixtures/art/CREDITS.txt)).

Released under the [MIT licence](LICENSE).

FrameDeck is an independent project. It is not affiliated with, endorsed by or supported by Samsung. Samsung
and The Frame are trademarks of Samsung Electronics.
