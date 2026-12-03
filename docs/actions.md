# Actions

<!-- Written by scripts/docs.py from services.yaml and translations/en.json. Do not edit by hand. -->

Every action is available in **Developer tools > Actions** and in the automation editor, with the same
descriptions as below, in English and in French.

Unless noted, an action takes a **target**: one or several Frame TVs, designated by any of their entities,
by device, area, floor or label. Every action answers with data an automation can use
(`response_variable`); the answer holds one entry per TV under `results`.

| Action | What it does |
|---|---|
| [`framedeck.send_picture`](#framedecksend_picture) | Checks a picture, lays it out for the screen and sends it to the TV. Answers with what was sent and how good it is. |
| [`framedeck.check_picture`](#framedeckcheck_picture) | Measures a picture against the screen without sending it: quality, sharpness, how much a crop would cut, and the layout that suits it. |
| [`framedeck.send_collage`](#framedecksend_collage) | Arranges up to six pictures on one screen-sized picture and sends it. |
| [`framedeck.send_wall`](#framedecksend_wall) | Cuts one picture into panels, one per TV hung side by side, and shows them together. |
| [`framedeck.send_gallery_artwork`](#framedecksend_gallery_artwork) | Sends a work of the FrameDeck gallery: public-domain masterpieces already prepared in 4K for the Frame. |
| [`framedeck.search_gallery`](#framedecksearch_gallery) | Answers with a page of works of the gallery and their keys, without sending anything. |
| [`framedeck.show_artwork`](#framedeckshow_artwork) | Puts a picture that is already on the TV on screen, and checks that the TV displays it. |
| [`framedeck.show_random`](#framedeckshow_random) | Picks one of the pictures stored on the TV, other than the one on screen. |
| [`framedeck.delete_artworks`](#framedeckdelete_artworks) | Deletes pictures from the TV. Art Store pictures are never touched. |
| [`framedeck.set_favorite`](#framedeckset_favorite) | Adds a picture to the TV's favorites, or removes it. |
| [`framedeck.set_matte`](#framedeckset_matte) | Changes the matte of a stored picture. A TV only allows it for pictures this integration sent. |
| [`framedeck.set_rotation`](#framedeckset_rotation) | Sets how often the TV changes picture by itself. The slideshow runs on the TV. |
| [`framedeck.list_artworks`](#framedecklist_artworks) | Answers with the pictures stored on the TV and the one on screen. |
| [`framedeck.send_museum_artwork`](#framedecksend_museum_artwork) | Sends a work of the FrameDeck gallery: public-domain masterpieces already prepared in 4K for the Frame. (Former name of framedeck.send_gallery_artwork: the museums were replaced by the FrameDeck gallery.) |
| [`framedeck.search_museums`](#framedecksearch_museums) | Answers with a page of works of the gallery and their keys, without sending anything. (Former name of framedeck.search_gallery: the museums were replaced by the FrameDeck gallery.) |

## `framedeck.send_picture`

**Send a picture.** Checks a picture, lays it out for the screen and sends it to the TV. Answers with what was sent and how good it is.

| Field | Values | Default | |
|---|---|---|---|
| `source` **(required)** | text |  | A file or a folder (/media/photos/beach.jpg, /media/photos), a web address, a media source, or a camera or image entity (camera.front_door). From a folder, one picture is chosen. |
| `pick` | `random`, `newest`, `oldest`, `daily` | `random` | Which picture of a folder: at random, the newest, the oldest, or one per day (the same all day). |
| `fit` | `auto`, `keep`, `fill`, `fit`, `fit_blur`, `framed` |  | How the picture is laid on the screen. Automatic chooses from the picture's shape: kept as it is when it matches the screen, cropped when little is lost, shown whole on a blurred background otherwise. |
| `focus` | `smart`, `center`, `top`, `bottom`, `left`, `right` | `smart` | What a crop keeps. Smart looks for where the detail of the picture is. |
| `matte` | text |  | The TV's own matte, as type_colour (shadowbox_polar, modern_warm...) or none. The types and colours your TV offers are listed in the device's diagnostics. |
| `frame` | `none`, `christmas`, `festive`, `snow`, `winter`, `valentine`, `halloween`, `gilded` |  | A decorated frame drawn around the picture (Christmas, snow, Valentine's Day...). It replaces the TV's matte. |
| `effect` | `original`, `mist`, `sunwash`, `ember`, `noir`, `fade` |  | A look applied to the picture before it is sent. |
| `effect_strength` | 0 to 1 |  | From 0 (none) to 1 (full). |
| `grain` | 0 to 1 |  | From 0 (none) to 1 (strong). |
| `title` | text |  | The name of the picture in Home Assistant, and the first line of the caption. |
| `subtitle` | text |  | The second line of the caption (artist, date, place). |
| `caption` | `true` / `false` | `false` | Write the title and the second line in a corner of the picture, like a museum label. |
| `caption_position` | `bottom_left`, `bottom_right`, `top_left`, `top_right` | `bottom_left` | Where the caption is written. |
| `background` | text |  | The colour of the bars when the whole picture is shown with plain bars, as #rrggbb. |
| `show` | `true` / `false` | `true` | Put the picture on screen once it is sent. Off: it is only added to the TV's pictures. |
| `slot` | text |  | A name of your choice (doorbell, daily...). A picture sent to a slot replaces the previous one sent to the same slot, which is deleted from the TV. |
| `min_quality` | `none`, `low`, `fair`, `good`, `excellent` |  | Refuse the picture when its resolution is below this level for the screen. |
| `reuse` | `true` / `false` | `true` | When the same picture, prepared the same way, is already on the TV, show that one instead of sending it again. |

**Answers with:** `content_id`, `reused`, `shown`, `replaced`, `fit`, `matte`, `sent_width`, `sent_height`, `sent_bytes`, `quality`, `sharpness`, `crop_loss`, `notes` and the full `report`, per TV.

## `framedeck.check_picture`

**Check a picture.** Measures a picture against the screen without sending it: quality, sharpness, how much a crop would cut, and the layout that suits it.

| Field | Values | Default | |
|---|---|---|---|
| `source` **(required)** | text |  | A file or a folder (/media/photos/beach.jpg, /media/photos), a web address, a media source, or a camera or image entity (camera.front_door). From a folder, one picture is chosen. |
| `pick` | `random`, `newest`, `oldest`, `daily` | `random` | Which picture of a folder: at random, the newest, the oldest, or one per day (the same all day). |
| `matte` | text |  | The TV's own matte, as type_colour (shadowbox_polar, modern_warm...) or none. The types and colours your TV offers are listed in the device's diagnostics. |

**Answers with:** `quality`, `width`, `height`, `megapixels`, `sharp_fill`, `sharp_fit`, `crop_loss`, `bars`, `recommended_fit`, `issues`, `meets_minimum`, per TV. Nothing is sent.

## `framedeck.send_collage`

**Send a collage.** Arranges up to six pictures on one screen-sized picture and sends it.

| Field | Values | Default | |
|---|---|---|---|
| `sources` **(required)** | text |  | Files, web addresses, cameras, or one folder from which the pictures are taken. |
| `count` | 1 to 6 |  | How many pictures to take from a folder. Empty: as many as the layout holds. |
| `pick` | `random`, `newest`, `oldest`, `daily` | `random` | Which picture of a folder: at random, the newest, the oldest, or one per day (the same all day). |
| `layout` | `auto`, `pair`, `featured`, `grid`, `triptych`, `strip`, `free` | `auto` | Automatic chooses from the number of pictures. |
| `background` | text | `night` | night, cream, stone, sage, terracotta, navy, or any colour as #rrggbb. |
| `gutter` | 0 to 0.05 | `0.02` | The space between pictures. |
| `effect` | `original`, `mist`, `sunwash`, `ember`, `noir`, `fade` |  | A look applied to the picture before it is sent. |
| `effect_strength` | 0 to 1 |  | From 0 (none) to 1 (full). |
| `grain` | 0 to 1 |  | From 0 (none) to 1 (strong). |
| `title` | text |  | The name of the collage in Home Assistant. |
| `show` | `true` / `false` | `true` | Put the picture on screen once it is sent. Off: it is only added to the TV's pictures. |
| `slot` | text |  | A name of your choice (doorbell, daily...). A picture sent to a slot replaces the previous one sent to the same slot, which is deleted from the TV. |

**Answers with:** The `pictures` used, and per TV `content_id`, `shown`, `replaced`, `sent_width`, `sent_height`, `sent_bytes`.

## `framedeck.send_wall`

**Spread a picture over several TVs.** Cuts one picture into panels, one per TV hung side by side, and shows them together.

Takes no target.

| Field | Values | Default | |
|---|---|---|---|
| `screens` **(required)** | entities |  | The TVs in the order they hang on the wall. |
| `source` **(required)** | text |  | A file or a folder (/media/photos/beach.jpg, /media/photos), a web address, a media source, or a camera or image entity (camera.front_door). From a folder, one picture is chosen. |
| `pick` | `random`, `newest`, `oldest`, `daily` | `random` | Which picture of a folder: at random, the newest, the oldest, or one per day (the same all day). |
| `gap` | 0 to 0.5 |  | The distance between two screens, as a fraction of one screen's width (0.03 = 3 %). That strip of the picture is skipped, so lines stay straight from one TV to the next. Empty: the TV's own option. |
| `focus` | `smart`, `center`, `top`, `bottom`, `left`, `right` | `smart` | What a crop keeps. Smart looks for where the detail of the picture is. |
| `effect` | `original`, `mist`, `sunwash`, `ember`, `noir`, `fade` |  | A look applied to the picture before it is sent. |
| `effect_strength` | 0 to 1 |  | From 0 (none) to 1 (full). |
| `grain` | 0 to 1 |  | From 0 (none) to 1 (strong). |
| `title` | text |  | The name of the picture in Home Assistant, and the first line of the caption. |
| `show` | `true` / `false` | `true` | Put the picture on screen once it is sent. Off: it is only added to the TV's pictures. |
| `slot` | text |  | A name of your choice (doorbell, daily...). A picture sent to a slot replaces the previous one sent to the same slot, which is deleted from the TV. |

**Answers with:** One entry per screen, in the order given, with its `panel` number, `content_id` and `shown`.

## `framedeck.send_gallery_artwork`

**Send a gallery artwork.** Sends a work of the FrameDeck gallery: public-domain masterpieces already prepared in 4K for the Frame.

| Field | Values | Default | |
|---|---|---|---|
| `query` | text |  | A word, an artist, a subject (monet, sunflowers, winter). Empty: any work of the gallery. |
| `artwork` | text |  | The key of one work, as given by a search (gallery:claude-monet-water-lilies). The search is then ignored. |
| `collection` | text |  | Only this collection of the gallery (impressionists, sea, japan...). Empty: all of them. |
| `pick` | `random`, `daily` | `random` | At random, or the picture of the day: the same work all day (the same as in the FrameDeck apps), another one tomorrow. |
| `same_on_all` | `true` / `false` | `true` | Off: each TV gets its own work. |
| `fit` | `auto`, `keep`, `fill`, `fit`, `fit_blur`, `framed` |  | How the picture is laid on the screen. Automatic chooses from the picture's shape: kept as it is when it matches the screen, cropped when little is lost, shown whole on a blurred background otherwise. |
| `focus` | `smart`, `center`, `top`, `bottom`, `left`, `right` | `smart` | What a crop keeps. Smart looks for where the detail of the picture is. |
| `matte` | text |  | The TV's own matte, as type_colour (shadowbox_polar, modern_warm...) or none. The types and colours your TV offers are listed in the device's diagnostics. |
| `frame` | `none`, `christmas`, `festive`, `snow`, `winter`, `valentine`, `halloween`, `gilded` |  | A decorated frame drawn around the picture (Christmas, snow, Valentine's Day...). It replaces the TV's matte. |
| `effect` | `original`, `mist`, `sunwash`, `ember`, `noir`, `fade` |  | A look applied to the picture before it is sent. |
| `effect_strength` | 0 to 1 |  | From 0 (none) to 1 (full). |
| `grain` | 0 to 1 |  | From 0 (none) to 1 (strong). |
| `caption` | `true` / `false` | `false` | Write the title and the second line in a corner of the picture, like a museum label. |
| `caption_position` | `bottom_left`, `bottom_right`, `top_left`, `top_right` | `bottom_left` | Where the caption is written. |
| `background` | text |  | The colour of the bars when the whole picture is shown with plain bars, as #rrggbb. |
| `show` | `true` / `false` | `true` | Put the picture on screen once it is sent. Off: it is only added to the TV's pictures. |
| `slot` | text |  | A name of your choice (doorbell, daily...). A picture sent to a slot replaces the previous one sent to the same slot, which is deleted from the TV. |
| `min_quality` | `none`, `low`, `fair`, `good`, `excellent` |  | Refuse the picture when its resolution is below this level for the screen. |
| `reuse` | `true` / `false` | `true` | When the same picture, prepared the same way, is already on the TV, show that one instead of sending it again. |

**Answers with:** What `send_picture` answers, plus the `artwork` (`key`, `id`, `title`, `artist`, `year`, `description`, `collections`, `orientation`, `width`, `height`, `thumb_url`, `license`).

## `framedeck.search_gallery`

**Search the gallery.** Answers with a page of works of the gallery and their keys, without sending anything.

Takes no target.

| Field | Values | Default | |
|---|---|---|---|
| `query` | text |  | A word, an artist, a subject (monet, sunflowers, winter). Empty: any work of the gallery. |
| `collection` | text |  | Only this collection of the gallery (impressionists, sea, japan...). Empty: all of them. |
| `page` | 0 to 200 | `0` | 0 is the first page. |

**Answers with:** `items` (each like the `artwork` of `send_gallery_artwork`), `total`, `more` (is there another page), and the `collections` (`id`, `name`, `count`).

## `framedeck.show_artwork`

**Show a stored picture.** Puts a picture that is already on the TV on screen, and checks that the TV displays it.

| Field | Values | Default | |
|---|---|---|---|
| `content_id` **(required)** | text |  | The id the TV gave the picture (MY_F0012). |

**Answers with:** `shown`, per TV: whether the TV confirms it displays the picture.

## `framedeck.show_random`

**Show a random picture.** Picks one of the pictures stored on the TV, other than the one on screen.

| Field | Values | Default | |
|---|---|---|---|
| `favorites_only` | `true` / `false` | `false` | Choose among the favorites. |

**Answers with:** `content_id` and `shown`, per TV.

## `framedeck.delete_artworks`

**Delete pictures.** Deletes pictures from the TV. Art Store pictures are never touched.

| Field | Values | Default | |
|---|---|---|---|
| `content_ids` | text |  | The ids of the pictures to delete. |
| `sent_by_home_assistant` | `true` / `false` | `false` | Delete every picture this integration sent to the TV. Pictures sent from a phone or another app stay. |
| `keep_favorites` | `true` / `false` | `true` | Never delete a picture marked as a favorite. |

**Answers with:** `deleted`, `refused_by_tv`, `kept_favorites`, per TV.

## `framedeck.set_favorite`

**Mark as favorite.** Adds a picture to the TV's favorites, or removes it.

| Field | Values | Default | |
|---|---|---|---|
| `content_id` | text |  | The id the TV gave the picture (MY_F0012). Empty: the picture on screen. |
| `favorite` | `true` / `false` | `true` | Off removes it from the favorites. |

**Answers with:** `content_id` and `favorite`, per TV.

## `framedeck.set_matte`

**Change the matte.** Changes the matte of a stored picture. A TV only allows it for pictures this integration sent.

| Field | Values | Default | |
|---|---|---|---|
| `content_id` | text |  | The id the TV gave the picture (MY_F0012). Empty: the picture on screen. |
| `matte` **(required)** | text |  | The TV's own matte, as type_colour (shadowbox_polar, modern_warm...) or none. The types and colours your TV offers are listed in the device's diagnostics. |

**Answers with:** `content_id`, `matte` and `changed`, per TV.

## `framedeck.set_rotation`

**Set the slideshow.** Sets how often the TV changes picture by itself. The slideshow runs on the TV.

| Field | Values | Default | |
|---|---|---|---|
| `minutes` | 0 to 10080 |  | In minutes. 0 switches the slideshow off. |
| `shuffle` | `true` / `false` |  | Empty: unchanged. |

**Answers with:** `minutes`, `shuffle` and `confirmed_by_tv`, per TV.

## `framedeck.list_artworks`

**List the pictures.** Answers with the pictures stored on the TV and the one on screen.

**Answers with:** `current`, `art_mode`, `count` and `artworks` (each with `content_id`, `title`, `subtitle`, `source`, `favorite`, `matte`, `width`, `height`, `sent_by_home_assistant`), per TV.

## `framedeck.send_museum_artwork`

**Send a gallery artwork (0.1).** Sends a work of the FrameDeck gallery: public-domain masterpieces already prepared in 4K for the Frame. (Former name of framedeck.send_gallery_artwork: the museums were replaced by the FrameDeck gallery.)

| Field | Values | Default | |
|---|---|---|---|
| `query` | text |  | A word, an artist, a subject (monet, sunflowers, winter). Empty: any work of the gallery. |
| `artwork` | text |  | The key of one work, as given by a search (gallery:claude-monet-water-lilies). The search is then ignored. |
| `collection` | text |  | Only this collection of the gallery (impressionists, sea, japan...). Empty: all of them. |
| `pick` | `random`, `daily` | `random` | At random, or the picture of the day: the same work all day (the same as in the FrameDeck apps), another one tomorrow. |
| `same_on_all` | `true` / `false` | `true` | Off: each TV gets its own work. |
| `fit` | `auto`, `keep`, `fill`, `fit`, `fit_blur` |  | How the picture is laid on the screen. Automatic chooses from the picture's shape: kept as it is when it matches the screen, cropped when little is lost, shown whole on a blurred background otherwise. |
| `focus` | `smart`, `center`, `top`, `bottom`, `left`, `right` | `smart` | What a crop keeps. Smart looks for where the detail of the picture is. |
| `matte` | text |  | The TV's own matte, as type_colour (shadowbox_polar, modern_warm...) or none. The types and colours your TV offers are listed in the device's diagnostics. |
| `frame` | `none`, `christmas`, `festive`, `snow`, `winter`, `valentine`, `halloween`, `gilded` |  | A decorated frame drawn around the picture (Christmas, snow, Valentine's Day...). It replaces the TV's matte. |
| `effect` | `original`, `mist`, `sunwash`, `ember`, `noir`, `fade` |  | A look applied to the picture before it is sent. |
| `effect_strength` | 0 to 1 |  | From 0 (none) to 1 (full). |
| `grain` | 0 to 1 |  | From 0 (none) to 1 (strong). |
| `caption` | `true` / `false` | `false` | Write the title and the second line in a corner of the picture, like a museum label. |
| `caption_position` | `bottom_left`, `bottom_right`, `top_left`, `top_right` | `bottom_left` | Where the caption is written. |
| `background` | text |  | The colour of the bars when the whole picture is shown with plain bars, as #rrggbb. |
| `show` | `true` / `false` | `true` | Put the picture on screen once it is sent. Off: it is only added to the TV's pictures. |
| `slot` | text |  | A name of your choice (doorbell, daily...). A picture sent to a slot replaces the previous one sent to the same slot, which is deleted from the TV. |
| `min_quality` | `none`, `low`, `fair`, `good`, `excellent` |  | Refuse the picture when its resolution is below this level for the screen. |
| `reuse` | `true` / `false` | `true` | When the same picture, prepared the same way, is already on the TV, show that one instead of sending it again. |

**Answers with:** The same as `send_gallery_artwork`, which it now runs.

## `framedeck.search_museums`

**Search the gallery (0.1).** Answers with a page of works of the gallery and their keys, without sending anything. (Former name of framedeck.search_gallery: the museums were replaced by the FrameDeck gallery.)

Takes no target.

| Field | Values | Default | |
|---|---|---|---|
| `query` | text |  | A word, an artist, a subject (monet, sunflowers, winter). Empty: any work of the gallery. |
| `collection` | text |  | Only this collection of the gallery (impressionists, sea, japan...). Empty: all of them. |
| `page` | 0 to 200 | `0` | 0 is the first page. |

**Answers with:** The same as `search_gallery`, which it now runs.
