# macguffans — the site

a fully static, public-domain film player. every page is plain html/css/js,
no build step, no framework, no server. drop the `site/` folder onto any
static host and it works.

## what this is

two surfaces share the macguffans brand:

- **the extension** (`~/macguffans/extension/`) — annotates paid streaming
  films on prime, netflix, etc.
- **the site** (this folder) — hosts public domain films directly, with the
  same annotation sidebar, on pages we control end-to-end.

this repo is the site. it never talks to the extension.

## file map

```
site/
  index.html            homepage / landing
  films.html            catalog (driven by catalog.json)
  watch.html            player template — one file serves every film
  about.html            editorial about page
  styles.css            shared styles for every page
  player.js             player + sidebar logic (~500 lines)
  catalog.json          canonical catalog; drives films.html and validates
                        /watch.html?film=<slug>
  films/
    <slug>/
      metadata.json     title, year, director, runtime, editorial note
      annotations.json  annotation track (same schema as interstellar.json)
      poster.jpg        catalog poster (600x900 recommended)
      video.mp4         the film file (not checked in)
      README.md         per-film notes
  fonts/
    fraunces-latin.woff2
    inter-latin.woff2
  assets/
    favicon.svg
    og-image.png
```

the only files you edit to add a new film are `catalog.json` and the new
`films/<slug>/` folder. no code changes.

## local preview

the site needs to be served over http so `fetch()` can read the json files.
opening `index.html` directly with `file://` will work for the homepage, but
the catalog page and the player page both fetch json and will fail under
`file://` because of cors.

simplest preview:

```sh
cd ~/macguffans/site
python3 -m http.server 8000
```

then visit:

- `http://localhost:8000/` — homepage
- `http://localhost:8000/films.html` — catalog
- `http://localhost:8000/watch.html?film=sherlock-jr` — player
- `http://localhost:8000/about.html` — about

## deployment

the site is fully static — any of the following works with zero config:

- **netlify**: drag `~/macguffans/site/` onto app.netlify.com/drop
- **cloudflare pages**: `npx wrangler pages deploy ~/macguffans/site` or
  connect a git repo
- **vercel**: `vercel deploy ~/macguffans/site`
- **github pages**: push `site/` to a branch and enable pages
- a bare s3 bucket + cloudfront distribution also works

### custom domain

point `macguffans.com` at the deployment:

- netlify / vercel / cloudflare pages: add the custom domain in the dashboard
  and follow their dns instructions (usually a single `cname` record).
- update the absolute urls in the og meta tags in `index.html`, `films.html`,
  `about.html`, and `watch.html` to the final domain.

### https

every modern static host gives you free https via let's encrypt. do not
deploy the site over plain http — the video player relies on referrer
policy and some browsers will block playback.

### where the video files should live in production

for the initial launch with a single film bundled alongside the rest of the
static assets, everything can sit in one place — a ~500 mb netlify site is
fine.

once the catalog grows past ~2 gb total, move the video files to object
storage. the recommended choice is **cloudflare r2**:

- $0.015 per gb-month for storage
- zero egress fees (no per-gb bandwidth cost)
- worldwide presence via cloudflare's cdn

to switch a film to r2:

1. upload `video.mp4` to a public r2 bucket
2. update `films/<slug>/metadata.json` to add a `video_url` field pointing
   at the cdn url
3. update `player.js` to prefer `video_url` over the default relative path
   if it's present

(the current build always uses the relative path; the r2 switch is a small
follow-up.)

## adding a new film

```sh
# 1. create the film folder
mkdir -p films/<slug>

# 2. populate it
cp /path/to/encoded/video.mp4 films/<slug>/video.mp4
# create metadata.json (title, year, director, runtime, editorial_note)
# create annotations.json (run the annotation pipeline)
# add a poster.jpg

# 3. add an entry to catalog.json with "available": true
```

then reload the catalog page — the new film appears without touching any
html.

## what the launch catalog still needs

this build creates the **infrastructure** and the **player**. it does not
include any real content. before the site can ship publicly:

- [ ] run the macguffans annotation pipeline on sherlock jr. and replace
      `films/sherlock-jr/annotations.json`
- [ ] drop a real `films/sherlock-jr/video.mp4` (h.264 720p, sourced from
      the internet archive)
- [ ] replace the placeholder `films/sherlock-jr/poster.jpg` with a real
      poster image
- [ ] flip `"available": false` → `"available": true` in `catalog.json`
- [ ] decide whether to host video on r2 or bundle; if r2, update the
      player as described above
- [ ] point `macguffans.com` at the deployment
- [ ] update the `og:url` meta tags in every page from `macguffans.com`
      placeholder to the final domain
- [ ] (optional) build a real `/extension` landing page and wire the
      "get the extension" button on the homepage to the chrome web store

## privacy

no analytics. no tracking pixels. no cookies. no consent banner. the only
persistent data is first-party `localStorage` for:

- the player's view-mode preference (`pause` vs `always`)
- the reviewer's edit decisions on the watch page (keyed by film slug)

both are used exclusively for rendering the ui to you on your next visit
and are not transmitted anywhere.

## brand

- "macguffans" is always lowercase. everywhere. in html, alt text, meta
  tags, and these docs.
- film titles use their actual capitalization (`Sherlock Jr.`, not
  `sherlock jr.`) because they're proper nouns that aren't part of the
  brand.
- fonts: fraunces (serif) and inter (sans), both self-hosted in `fonts/`.
  no google fonts cdn, no external calls.
- palette, grain overlay, and typography match `~/macguffans/index.html`
  (the holding page) so the surfaces feel like one product.
