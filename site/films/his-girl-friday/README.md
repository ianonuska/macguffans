# his girl friday — film asset placeholder

this folder holds the static assets for his girl friday (1940, howard hawks).
when the real film is ready to ship, drop the video file here as:

    films/his-girl-friday/video.mp4

## format

- h.264 mp4, 720p, aac audio
- target around 1.3 gb for a 92-minute film at the above settings
- the file must be named `video.mp4` exactly — the player loads it via a
  relative path from `watch.html?film=his-girl-friday`

## source

the film is in the public domain in the us. find the highest-quality
version on https://archive.org/details/ by searching for "his girl friday
1940". multiple copies exist; pick the one with the cleanest audio and
transfer quality, then re-encode to the format above before placing it
here.

## to ship this film publicly

1. drop the real `video.mp4` in this folder.
2. run the macguffans annotation pipeline; drop `annotations.json` here.
3. replace `poster.jpg` with a real poster image.
4. in `/catalog.json`, flip `"available": false` → `"available": true`.
