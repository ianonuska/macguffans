# macguffans

film commentary that appears when you pause.

This is the Chrome extension for v1 — **Interstellar (2014)** on **Prime Video**, no other films, no other streamers. Everything is local: zero network requests, no accounts, no telemetry.

## install (developer mode)

1. Open `chrome://extensions` in Chrome
2. Enable **Developer mode** (top right toggle)
3. Click **Load unpacked**
4. Select this directory: `~/macguffans/extension/`
5. The macguffans icon should appear in the Chrome toolbar

Clicking the icon in the toolbar opens a small popup that shows detection status. The real interaction happens in the sidebar that gets injected into the Prime Video page itself.

## use

1. Navigate to Interstellar on Prime Video (`amazon.com` or `primevideo.com`)
2. Start playing the film
3. **pause mode** (default): pause the video and the sidebar slides in from the right
4. **always mode**: click the **pause** button in the sidebar header and it becomes **always** — the sidebar stays visible and updates its content as the film plays

The sidebar shows the current scene's header (time range, location, one-sentence summary) and all annotations that belong to that scene. The annotation closest to your current playback position is expanded by default; other annotations in the same scene are collapsed. Click any collapsed card to expand it.

Spoiler-gated annotations (there are 19 of them) show a dashed red cover with "tap to reveal spoiler." Those are annotations that can't exist without forward knowledge of the film — you only want to read them if you've already seen it (or are re-watching).

## review mode

Review mode lets you triage annotations while you watch, so you can clean up the catalog as you go.

1. Click **review off** in the sidebar header to flip it to **review on**
2. A small keyboard-shortcut legend appears in the bottom-right corner
3. While the closest annotation is expanded, use:
   - **K** — keep (mark approved)
   - **C** — cut (mark for removal, body goes strikethrough)
   - **R** — rewrite (opens a text field for a note about what to change)
   - **N** — jump to next annotation in the scene
   - **P** — jump to previous annotation in the scene
4. Keyboard shortcuts only fire when review mode is on and you're not typing in a text field
5. Decisions persist to `chrome.storage.local`, so they survive page reloads and browser restarts

When you're done reviewing:

1. Click the **?** button in the sidebar header
2. Click **export edits** in the settings overlay
3. A file called `edits.json` downloads to your default downloads folder
4. Move it to `~/macguffans/`
5. Run:

   ```
   cd ~/macguffans
   python apply_review_edits.py
   ```

   The script backs up `interstellar.json` to `interstellar.pre_review_<timestamp>.json`, then applies the edits:
   - **keep**: no-op (the annotation stays as-is)
   - **cut**: removes the annotation from its scene
   - **rewrite**: leaves the annotation in place but adds a `_rewrite_note` field you can act on later by hand

## fonts

This directory ships with two woff2 font files downloaded from Google Fonts / rsms.me:

- `fonts/fraunces.woff2` — [Fraunces](https://fonts.google.com/specimen/Fraunces) (Latin subset, variable weight)
- `fonts/inter.woff2` — [Inter](https://rsms.me/inter/) (Regular)

If those files are missing or corrupted, the sidebar and popup fall back to the system serif and sans-serif stacks (Georgia and `-apple-system`/`system-ui`) and still work — the typography is just not as tight.

## architecture

- **manifest.json** — Manifest V3 config
- **content.js** — runs on every Prime Video URL. Detects Interstellar, finds the `<video>` element, injects the sidebar, handles play/pause, matches current playback timestamp to a scene in `interstellar.json`, renders annotations
- **background.js** — service worker. Logs install events, nothing else. The content script does all the heavy lifting
- **popup.html / popup.js / popup.css** — the popup that opens when you click the extension icon. Shows detection status and a stat block
- **sidebar.html** — the HTML template the content script loads via `fetch(chrome.runtime.getURL('sidebar.html'))`
- **sidebar.css** — injected by the manifest into every Prime Video page. All selectors are namespaced `.macguffans-*` to avoid touching Prime's DOM
- **interstellar.json** — the annotation catalog (104 scenes, 105 annotations)

## what this extension does NOT do

- No network requests. The catalog is bundled; the extension never talks to a server
- No telemetry, analytics, or error reporting
- No accounts, no login, no payment gating
- No modification of Prime Video's player or DOM beyond injecting the sidebar into `<body>`
- No keyboard shortcut overrides that collide with Prime's own shortcuts (review shortcuts only fire when review mode is explicitly on)
- No support for other films or other streamers — that's v1.1

## version

v0.1.0 — Interstellar only, Prime Video only.
