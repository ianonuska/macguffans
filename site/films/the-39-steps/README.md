# the 39 steps — film asset placeholder

this folder holds the static assets for the 39 steps (1935, alfred hitchcock).
when the real film is ready to ship, drop the video file here as:

    films/the-39-steps/video.mp4

## format

- h.264 mp4, 720p, aac audio
- target around 1.2 gb for an 86-minute film at the above settings
- the file must be named `video.mp4` exactly — the player loads it via a
  relative path from `watch.html?film=the-39-steps`

## source

the film is in the public domain. source a clean encode from the internet
archive:

    https://archive.org/details/the_39_steps_1935

if that specific item has been removed or replaced, search archive.org for
"the 39 steps 1935" and pick the highest-quality available copy. re-encode
whatever you download to the format above before placing it here.

## what else lives here

- `metadata.json` — title, year, director, runtime, editorial note. loaded
  by the player header.
- `annotations.json` — the macguffans annotation track. **does not exist
  yet.** create it by running the annotation pipeline on the film.
- `poster.jpg` — 600x900 placeholder poster. replace with a real poster.

## to ship the 39 steps publicly

1. drop the real `video.mp4` in this folder (or upload it to cloudflare r2
   and point the player at a cdn url).
2. run the macguffans annotation pipeline on the film; drop
   `annotations.json` in this folder.
3. replace `poster.jpg` with a real poster image.
4. in `/catalog.json`, flip `"available": false` → `"available": true`.

that's it. the catalog card becomes clickable and the player works.
