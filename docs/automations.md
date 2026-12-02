# Automations

Recipes to copy. Each automation below has been loaded and run in Home Assistant 2026.11 against a simulated
Frame (not yet against a physical TV); adapt the entity names and folders to yours. The five most common ones are also available as
[blueprints](../README.md#blueprints), which need no YAML at all.

Every FrameDeck action answers with data. `response_variable` gives it to the rest of the automation, with one
entry per TV under `results`.

- [A Christmas frame in December](#a-christmas-frame-in-december)
- [A collage of the week's photos](#a-collage-of-the-weeks-photos)
- [One panorama over two TVs](#one-panorama-over-two-tvs)
- [Only good pictures on the wall](#only-good-pictures-on-the-wall)
- [A quiet wall at night](#a-quiet-wall-at-night)
- [Favorites when guests are here](#favorites-when-guests-are-here)
- [Say what is on the wall](#say-what-is-on-the-wall)
- [A monthly clean-up](#a-monthly-clean-up)
- [The picture on screen, on a dashboard](#the-picture-on-screen-on-a-dashboard)

## A Christmas frame in December

One of your photos every morning, inside a decorated frame during December and plain the rest of the year.
The `slot` makes each day's picture replace the previous one on the TV.

```yaml
alias: Photo of the day, festive in December
triggers:
  - trigger: time
    at: "08:00:00"
actions:
  - action: framedeck.send_picture
    target:
      entity_id: media_player.living_room_frame
    data:
      source: /media/photos
      pick: daily
      frame: "{{ 'christmas' if now().month == 12 else 'none' }}"
      slot: photo_of_the_day
```

## A collage of the week's photos

Every Sunday, the four newest pictures of a folder on one screen.

```yaml
alias: Sunday collage
triggers:
  - trigger: time
    at: "09:00:00"
conditions:
  - condition: time
    weekday:
      - sun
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

Layouts: `pair`, `featured` (one large, the others beside), `grid`, `triptych`, `strip`, `free` (prints laid on
a table), or `auto` to choose from the number of pictures. Backgrounds: `night`, `cream`, `stone`, `sage`,
`terracotta`, `navy`, or any colour as `"#rrggbb"`.

## One panorama over two TVs

Two Frames hung side by side show one picture. `screens` lists the TVs from left to right. `gap` is the
distance between the two screens as a fraction of one screen's width: that strip of the picture is skipped, so
a horizon stays straight from one TV to the next. Measure it once: 5 cm between two 55-inch screens (121 cm
wide) is `0.04`.

```yaml
alias: Panorama on the two Frames
triggers:
  - trigger: time
    at: "18:00:00"
actions:
  - action: framedeck.send_wall
    data:
      screens:
        - media_player.living_room_frame
        - media_player.dining_room_frame
      source: /media/panoramas
      pick: daily
      gap: 0.04
      slot: panorama
```

A panorama needs to be wide: for two 4K screens, 7680 pixels or more keep it sharp.

## Only good pictures on the wall

When a new file lands in a watched folder (here with Home Assistant's
[Folder Watcher](https://www.home-assistant.io/integrations/folder_watcher/)), measure it first. Send it when
it is good enough for a 4K screen, and say why when it is not.

```yaml
alias: Check a new photo before it goes on the wall
triggers:
  - trigger: event
    event_type: folder_watcher
    event_data:
      event_type: closed
actions:
  - action: framedeck.check_picture
    target:
      entity_id: media_player.living_room_frame
    data:
      source: "{{ trigger.event.data.path }}"
    response_variable: check
  - variables:
      report: "{{ check.results[0] }}"
  - if:
      - condition: template
        value_template: "{{ report.quality in ['good', 'excellent'] }}"
    then:
      - action: framedeck.send_picture
        target:
          entity_id: media_player.living_room_frame
        data:
          source: "{{ trigger.event.data.path }}"
          fit: "{{ report.recommended_fit }}"
    else:
      - action: persistent_notification.create
        data:
          title: Not sent to the Frame
          message: >-
            {{ trigger.event.data.file }} is {{ report.width }} x {{ report.height }}:
            {{ report.quality }} quality for this screen.
```

The same guard exists as a single field: `min_quality: good` on `send_picture` refuses the picture with an
error instead.

## A quiet wall at night

The TV's own slideshow changes picture every hour during the day and stays still at night.

```yaml
alias: Quiet wall at night
triggers:
  - trigger: time
    at: "22:00:00"
    id: night
  - trigger: time
    at: "07:00:00"
    id: day
actions:
  - action: framedeck.set_rotation
    target:
      entity_id: media_player.living_room_frame
    data:
      minutes: "{{ 0 if trigger.id == 'night' else 60 }}"
```

The slideshow select entity offers the intervals of the TV's own menu: 3 or 15 minutes, 1 or 12 hours, 1 or
7 days. `set_rotation` passes the minutes to the TV as they are, and its answer says whether the TV confirmed
them (`confirmed_by_tv`). For a rhythm the TV does not offer, trigger `framedeck.show_random` from a time
pattern instead.

## Favorites when guests are here

Mark the pictures you are proud of as favorites (on the card, or with the TV's remote), then show only those
when a helper is switched on.

```yaml
alias: Best pictures for guests
triggers:
  - trigger: state
    entity_id: input_boolean.guests
    to: "on"
  - trigger: time_pattern
    minutes: "/20"
conditions:
  - condition: state
    entity_id: input_boolean.guests
    state: "on"
actions:
  - action: framedeck.show_random
    target:
      entity_id: media_player.living_room_frame
    data:
      favorites_only: true
```

## Say what is on the wall

`framedeck_artwork_changed` fires whenever the picture on screen changes, whoever changed it: Home Assistant,
the remote, a phone or the TV's slideshow.

```yaml
alias: Say what is on the wall
triggers:
  - trigger: event
    event_type: framedeck_artwork_changed
actions:
  - action: persistent_notification.create
    data:
      title: "{{ trigger.event.data.name }}"
      message: "Now showing: {{ trigger.event.data.title or trigger.event.data.content_id }}"
      notification_id: framedeck_now_showing
```

A picture has a title when Home Assistant sent it (a work of the gallery, or a `title` you gave); other pictures are
known by the id the TV gave them.

## A monthly clean-up

Deletes what Home Assistant sent, and nothing else: favorites stay, and so do the pictures sent from a phone
and those of the Art Store.

```yaml
alias: Clean the Frame every month
triggers:
  - trigger: time
    at: "04:00:00"
conditions:
  - condition: template
    value_template: "{{ now().day == 1 }}"
actions:
  - action: framedeck.delete_artworks
    target:
      entity_id: media_player.living_room_frame
    data:
      sent_by_home_assistant: true
      keep_favorites: true
```

To keep a rolling number instead, set **Pictures to keep** in the integration's options: nothing to automate.

## The picture on screen, on a dashboard

The image entity works in any picture card, without the FrameDeck card. This one is a card, not an automation,
and is given as a starting point:

```yaml
type: picture-entity
entity: image.living_room_frame_artwork
show_state: false
tap_action:
  action: perform-action
  perform_action: button.press
  target:
    entity_id: button.living_room_frame_next_artwork
```
