"""Screenshot the watch page at iPhone-ish mobile width (375x812)."""
import os
import sys
from playwright.sync_api import sync_playwright

LABEL = sys.argv[1] if len(sys.argv) > 1 else "mobile"
URL = "http://localhost:8765/watch.html?film=sherlock-jr"
OUT = f"/Users/ianonuska/macguffans/_{LABEL}-375.png"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    ctx = browser.new_context(
        viewport={"width": 375, "height": 812},
        device_scale_factor=2,
        has_touch=True,
        is_mobile=True,
        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1",
    )
    page = ctx.new_page()
    page.goto(URL, wait_until="load", timeout=45000)
    # sidebar-scroll is display:none on mobile, so wait for it as "attached"
    # not "visible". Then give it time to populate with annotations.
    page.wait_for_selector("#sidebar-scroll", state="attached", timeout=15000)
    import time
    time.sleep(4)
    # Screenshot just the visible viewport (NOT the full page) so we see
    # what a real user sees above the fold
    page.screenshot(path=OUT, full_page=False)
    print(f"saved: {OUT}  ({os.path.getsize(OUT)} bytes)")

    # Also dump a quick structural snapshot
    info = page.evaluate("""() => {
        const pw = document.getElementById('player-wrap');
        const pc = document.getElementById('player-column');
        const sb = document.getElementById('sidebar');
        const ss = document.getElementById('sidebar-scroll');
        const vid = document.getElementById('video');
        const pctrl = document.getElementById('player-controls');
        const playBtn = document.getElementById('play-btn');
        const rect = e => e ? Object.fromEntries(['x','y','width','height'].map(k => [k, Math.round(e.getBoundingClientRect()[k])])) : null;
        return {
            viewport: { w: window.innerWidth, h: window.innerHeight },
            video: rect(vid),
            playerWrap: rect(pw),
            sidebar: rect(sb),
            sidebarScroll: rect(ss),
            playerControls: rect(pctrl),
            playBtn: rect(playBtn),
            sidebarHeaderExists: !!document.querySelector('.sidebar-header'),
            wordmarkSpans: document.querySelectorAll('.wordmark').length,
            modeButtonsInSidebar: document.querySelectorAll('#sidebar .mode-btn').length,
            annotationsInDOM: document.querySelectorAll('#sidebar-scroll .annotation').length,
        };
    }""")
    import json
    print(json.dumps(info, indent=2))
    browser.close()
