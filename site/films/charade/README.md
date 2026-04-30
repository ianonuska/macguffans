# charade — film asset placeholder

this folder holds the static assets for charade (1963, stanley donen).
when the real film is ready to ship, drop the video file here as:

    films/charade/video.mp4

## format

- h.264 mp4, 720p, aac audio
- target around 1.7 gb for a 113-minute film at the above settings
- the file must be named `video.mp4` exactly — the player loads it via a
  relative path from `watch.html?film=charade`

## source

the film is in the public domain. find the highest-quality version on
https://archive.org/details/ by searching for "charade 1963 donen". multiple
copies usually exist; pick the one with the cleanest transfer, then
re-encode to the format above before placing it here.

## to ship this film publicly

1. drop the real `video.mp4` in this folder.
2. run the macguffans annotation pipeline; drop `annotations.json` here.
3. replace `poster.jpg` with a real poster image.
4. in `/catalog.json`, flip `"available": false` → `"available": true`.
