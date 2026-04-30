# nosferatu — film asset placeholder

this folder holds the static assets for nosferatu (1922, f. w. murnau).
when the real film is ready to ship, drop the video file here as:

    films/nosferatu/video.mp4

## format

- h.264 mp4, 720p, aac audio (silent film: an encoded music track is fine —
  james bernard's 1997 score or hans erdmann's original 1922 score if you
  can find a clean rip)
- target around 1.4 gb for a 94-minute film at the above settings
- the file must be named `video.mp4` exactly — the player loads it via a
  relative path from `watch.html?film=nosferatu`

## source

the film is in the public domain in the us. source a clean encode from the
internet archive:

    https://archive.org/details/Nosferatu1922HighDefinition

if that specific item has been removed or replaced, search archive.org for
"nosferatu 1922" and pick the highest-quality available copy. multiple
restorations exist with different tinting and intertitle translations; the
2013 f.w. murnau foundation restoration is the most faithful, the kino
lorber release is the most commonly circulated. re-encode whatever you
download to the format above before placing it here.

## what else lives here

- `metadata.json` — title, year, director, runtime, editorial note. loaded
  by the player header.
- `annotations.json` — the macguffans annotation track. **does not exist
  yet.** create it by running the annotation pipeline on the film.
- `poster.jpg` — 600x900 placeholder poster. replace with a real poster.

## to ship nosferatu publicly

1. drop the real `video.mp4` in this folder (or upload it to cloudflare r2
   and point the player at a cdn url).
2. run the macguffans annotation pipeline on the film; drop
   `annotations.json` in this folder.
3. replace `poster.jpg` with a real poster image.
4. in `/catalog.json`, flip `"available": false` → `"available": true`.
