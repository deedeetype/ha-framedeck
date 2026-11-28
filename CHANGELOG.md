# Changelog

## Unreleased

- New `fit: framed`: the whole picture, smaller, on a light mat with a soft shadow, over a dark, heavily
  blurred copy of itself. Made for album covers and square photos, so they look like a framed print instead of
  a picture with bars. The background follows the picture: the darker the picture, the darker the background.

## 0.1.0 (2026-11-27)

First release.

- Samsung The Frame TVs from 2020 onwards, found on the network or added by address, paired once on the TV.
- Per TV: a media player with the gallery and the museums in its media browser, the picture on screen as an
  image, Art Mode and shuffle switches, brightness, slideshow interval, four buttons and three sensors.
- Thirteen actions: send a picture (from a file, a folder, a web address, a media source, a camera or an image
  entity), check a picture, collage, one picture over several TVs, museum artwork, museum search, show, show
  at random, delete, favorite, matte, slideshow, list.
- Every picture measured against the screen before it is sent; an optional minimum quality.
- Public-domain works from The Met, the Cleveland Museum of Art and the Rijksmuseum, without any key.
- Effects, film grain, seasonal frames and captions.
- Slots, no duplicate uploads, and an optional limit on what Home Assistant keeps on the TV.
- A dashboard card: gallery, museums, send.
- Five blueprints: artwork of the day, a photo of yours every day, art when someone is in the room, brightness
  that follows the room, doorbell snapshot.
- English and French.

Tested against a simulated Frame: automated tests on Home Assistant 2025.8.3 and 2026.10.4, and a trial in a
running Home Assistant 2026.11.3. Not yet verified against a physical TV: see the README.
