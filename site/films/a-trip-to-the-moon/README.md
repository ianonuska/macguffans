# a trip to the moon — film asset placeholder

this folder holds the static assets for a trip to the moon (1902, georges méliès).
when the real film is ready to ship, drop the video file here as:

    films/a-trip-to-the-moon/video.mp4

## format

- h.264 mp4, 720p, aac audio (silent film: an encoded music track is fine)
- target around 300 mb for a 13-minute film at the above settings
- the file must be named `video.mp4` exactly — the player loads it via a
  relative path from `watch.html?film=a-trip-to-the-moon`

## source

the film is in the public domain. find the highest-quality version on
https://archive.org/details/ by searching for "a trip to the moon 1902 melies". multiple
copies usually exist; pick the one with the cleanest transfer, then
re-encode to the format above before placing it here.

the 2011 hand-colored restoration (flicker alley / lobster films) is
the version to find — the black and white version is more common but
not what the film was originally shown as in 1902.

## to ship this film publicly

1. drop the real `video.mp4` in this folder.
2. run the macguffans annotation pipeline; drop `annotations.json` here.
3. replace `poster.jpg` with a real poster image.
4. in `/catalog.json`, flip `"available": false` → `"available": true`.
