# the passion of joan of arc — film asset placeholder

this folder holds the static assets for the passion of joan of arc (1928, carl th. dreyer).
when the real film is ready to ship, drop the video file here as:

    films/the-passion-of-joan-of-arc/video.mp4

## format

- h.264 mp4, 720p, aac audio (silent film: an encoded music track is fine)
- target around 1.2 gb for a 82-minute film at the above settings
- the file must be named `video.mp4` exactly — the player loads it via a
  relative path from `watch.html?film=the-passion-of-joan-of-arc`

## source

the film is in the public domain. find the highest-quality version on
https://archive.org/details/ by searching for "passion of joan of arc 1928 dreyer". multiple
copies usually exist; pick the one with the cleanest transfer, then
re-encode to the format above before placing it here.

multiple restorations exist at different frame rates (82 min at 24fps,
up to 110 min at 20fps). the criterion/gaumont restoration is the
definitive version if you can find it.

## to ship this film publicly

1. drop the real `video.mp4` in this folder.
2. run the macguffans annotation pipeline; drop `annotations.json` here.
3. replace `poster.jpg` with a real poster image.
4. in `/catalog.json`, flip `"available": false` → `"available": true`.
