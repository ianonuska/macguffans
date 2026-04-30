# the gold rush — film asset placeholder

this folder holds the static assets for the gold rush (1925, charlie chaplin).
when the real film is ready to ship, drop the video file here as:

    films/the-gold-rush/video.mp4

## format

- h.264 mp4, 720p, aac audio (silent film: an encoded music track is fine)
- target around 1.4 gb for a 95-minute film at the above settings
- the file must be named `video.mp4` exactly — the player loads it via a
  relative path from `watch.html?film=the-gold-rush`

## source

the film is in the public domain. find the highest-quality version on
https://archive.org/details/ by searching for "the gold rush 1925 chaplin". multiple
copies usually exist; pick the one with the cleanest transfer, then
re-encode to the format above before placing it here.

the 1925 silent version is the one you want — not the 1942 sound
reissue chaplin recut with his own narration. the silent is 95 min.

## to ship this film publicly

1. drop the real `video.mp4` in this folder.
2. run the macguffans annotation pipeline; drop `annotations.json` here.
3. replace `poster.jpg` with a real poster image.
4. in `/catalog.json`, flip `"available": false` → `"available": true`.
