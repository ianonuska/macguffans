# the general — film asset placeholder

this folder holds the static assets for the general (1926, buster keaton).
when the real film is ready to ship, drop the video file here as:

    films/the-general/video.mp4

## format

- h.264 mp4, 720p, aac audio (silent film: an encoded music track is fine)
- target around 1.0 gb for a 75-minute film at the above settings
- the file must be named `video.mp4` exactly — the player loads it via a
  relative path from `watch.html?film=the-general`

## source

the film is in the public domain. source a clean encode from the internet
archive:

    https://archive.org/details/silent-films-the-general

if that specific item has been removed or replaced, search archive.org for
"the general 1926 keaton" and pick the highest-quality available copy.
multiple restorations exist; the kino lorber release with the carl davis
score is the cleanest transfer commonly available. re-encode whatever you
download to the format above before placing it here.

## what else lives here

- `metadata.json` — title, year, director, runtime, editorial note. loaded
  by the player header.
- `annotations.json` — the macguffans annotation track. **does not exist
  yet.** create it by running the annotation pipeline on the film.
- `poster.jpg` — 600x900 placeholder poster. replace with a real poster.

## to ship the general publicly

1. drop the real `video.mp4` in this folder (or upload it to cloudflare r2
   and point the player at a cdn url).
2. run the macguffans annotation pipeline on the film; drop
   `annotations.json` in this folder.
3. replace `poster.jpg` with a real poster image.
4. in `/catalog.json`, flip `"available": false` → `"available": true`.
