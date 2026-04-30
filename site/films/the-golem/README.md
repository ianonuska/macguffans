# the golem — film asset placeholder

this folder holds the static assets for the golem: how he came into the world (1920, paul wegener).
when the real film is ready to ship, drop the video file here as:

    films/the-golem/video.mp4

## format

- h.264 mp4, 720p, aac audio (silent film: an encoded music track is fine)
- target around 1.3 gb for a 85-minute film at the above settings
- the file must be named `video.mp4` exactly — the player loads it via a
  relative path from `watch.html?film=the-golem`

## source

the film is in the public domain. find the highest-quality version on
https://archive.org/details/ by searching for "der golem wegener 1920". multiple
copies usually exist; pick the one with the cleanest transfer, then
re-encode to the format above before placing it here.

## to ship this film publicly

1. drop the real `video.mp4` in this folder.
2. run the macguffans annotation pipeline; drop `annotations.json` here.
3. replace `poster.jpg` with a real poster image.
4. in `/catalog.json`, flip `"available": false` → `"available": true`.
