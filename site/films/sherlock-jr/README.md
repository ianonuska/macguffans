# sherlock jr. — film asset placeholder

this folder holds the static assets for sherlock jr. (1924, buster keaton).
when the real film is ready to ship, drop the video file here as:

    films/sherlock-jr/video.mp4

## format

- h.264 mp4, 720p, aac audio (silent films: an encoded music track is fine)
- target around 800 mb for a 45-minute film at the above settings
- the file must be named `video.mp4` exactly — the player loads it via a
  relative path from `watch.html?film=sherlock-jr`

## source

the film is in the public domain. you can source a clean encode from the
internet archive:

    https://archive.org/details/SherlockJr

re-encode the archive file to the format above before placing it here — many
archive copies are large, variable-bitrate mpeg-2 transport streams that
don't play cleanly in browser `<video>` elements.

## what else lives here

- `metadata.json` — title, year, director, runtime, editorial note. loaded by
  the player header.
- `annotations.json` — the macguffans annotation track. currently contains
  placeholder scenes so the sidebar ui can be tested; replace with the real
  pipeline output before flipping `"available": true` in `/catalog.json`.
- `poster.jpg` — 600x900 placeholder poster. replace with a real poster.

## to ship sherlock jr. publicly

1. drop the real `video.mp4` in this folder (or upload it to cloudflare r2
   and point the player at a cdn url — see the root readme for that).
2. run the macguffans annotation pipeline on the film; replace
   `annotations.json` with the real output.
3. replace `poster.jpg` with a real poster image.
4. in `/catalog.json`, flip `"available": false` → `"available": true`.

that's it. the catalog card becomes clickable and the player works.
