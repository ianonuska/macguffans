"""Verify the mobile watch layout works end-to-end.

Tests in headless Chromium at 375×812 (iPhone-ish):
  - Initial state: single annotation card renders, scene header shows
  - Seeking to a multi-annotation scene: card updates, nav arrows appear
  - Clicking "next" arrow: advances to next annotation in the scene
  - Clicking "prev" arrow: goes back
  - Full page screenshot of both scenes (single-ann + multi-ann)
  - Desktop still works (1400×900)
"""
import time
from playwright.sync_api import sync_playwright

URL = "http://localhost:8765/watch.html?film=sherlock-jr"


def mobile_ctx(browser):
    return browser.new_context(
        viewport={"width": 375, "height": 812},
        device_scale_factor=2,
        has_touch=True,
        is_mobile=True,
        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1",
    )


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ===== MOBILE =====
        ctx = mobile_ctx(browser)
        page = ctx.new_page()
        page.goto(URL, wait_until="load", timeout=45000)
        page.wait_for_selector("#sidebar-scroll", state="attached", timeout=15000)
        time.sleep(4)

        print("=" * 60)
        print("MOBILE 375×812 — INITIAL STATE")
        print("=" * 60)

        state = page.evaluate("""() => {
            const ma = document.getElementById('mobile-ann');
            const mab = document.getElementById('mobile-ann-body');
            const nav = document.getElementById('mobile-ann-nav');
            const counter = document.getElementById('mobile-ann-counter');
            const loc = document.getElementById('mobile-ann-scene-location');
            const time_ = document.getElementById('mobile-ann-scene-time');
            const summary = document.getElementById('mobile-ann-scene-summary');
            const title = mab ? mab.querySelector('.ann-title') : null;
            const vid = document.getElementById('video');
            const vwrap = document.getElementById('player-wrap');
            const pctrl = document.getElementById('player-controls');
            const pbtn = document.getElementById('play-btn');
            const playOverlay = document.getElementById('play-overlay');
            const sbHeader = document.querySelector('.sidebar-header');
            const sbScroll = document.getElementById('sidebar-scroll');
            const rect = e => e ? Object.fromEntries(['x','y','width','height'].map(k => [k, Math.round(e.getBoundingClientRect()[k])])) : null;
            return {
                mobileAnnVisible: ma && getComputedStyle(ma).display !== 'none',
                mobileAnnHiddenAttr: ma ? ma.hidden : null,
                sceneLocation: loc ? loc.textContent : null,
                sceneTime: time_ ? time_.textContent : null,
                sceneSummary: summary ? summary.textContent.slice(0, 80) : null,
                annTitle: title ? title.textContent : null,
                navVisible: nav && !nav.hidden,
                counter: counter ? counter.textContent : null,
                videoRect: rect(vid),
                wrapRect: rect(vwrap),
                ctrlRect: rect(pctrl),
                ctrlTop: pctrl ? Math.round(pctrl.getBoundingClientRect().top) : null,
                ctrlBottom: pctrl ? Math.round(pctrl.getBoundingClientRect().bottom) : null,
                videoBottom: vid ? Math.round(vid.getBoundingClientRect().bottom) : null,
                sidebarTop: document.getElementById('sidebar') ? Math.round(document.getElementById('sidebar').getBoundingClientRect().top) : null,
                sidebarHeaderExists: !!sbHeader,
                sbScrollDisplay: sbScroll ? getComputedStyle(sbScroll).display : null,
                wordmarkCount: document.querySelectorAll('.wordmark').length,
                playOverlayRect: rect(playOverlay),
                playOverlayVisible: playOverlay && !playOverlay.hidden && getComputedStyle(playOverlay).display !== 'none',
            };
        }""")
        for k, v in state.items():
            print(f"  {k:<24s}  {v}")

        # Screenshot the initial state (first scene, first annotation)
        page.screenshot(path="/Users/ianonuska/macguffans/_after-375-initial.png", full_page=True)

        # ---- Seek to a scene we expect to have multiple annotations ----
        # Find a scene with >1 annotation by inspecting the catalog data
        scene_info = page.evaluate("""() => {
            // Access the player's internal scenes via window wrapper if exposed,
            // or re-read annotations.json from cache via the DOM-rendered data.
            const scroll = document.getElementById('sidebar-scroll');
            // Collect scene boundaries by finding .scene-header elements
            const headers = Array.from(scroll.querySelectorAll('.scene-header'));
            const result = [];
            for (let i = 0; i < headers.length; i++) {
                const h = headers[i];
                const timeEl = h.querySelector('.scene-time');
                const startTime = timeEl ? timeEl.textContent.trim() : null;
                // Count .annotation siblings until next .scene-header
                let count = 0;
                let node = h.nextElementSibling;
                while (node && !node.classList.contains('scene-header')) {
                    // skip scene-summary
                    if (node.classList.contains('annotation')) count++;
                    node = node.nextElementSibling;
                }
                result.push({ idx: i, startTime, count, location: h.querySelector('span') ? h.querySelector('span').textContent : null });
            }
            return result;
        }""")
        multi_scenes = [s for s in scene_info if s["count"] > 1]
        print()
        print(f"  scenes with multiple annotations: {len(multi_scenes)}")
        if multi_scenes:
            print(f"  first multi-ann scene: {multi_scenes[0]}")

        if multi_scenes:
            target = multi_scenes[0]
            # Convert HH:MM:SS to seconds and seek the video there
            parts = target["startTime"].split(":")
            if len(parts) == 3:
                seek_sec = int(parts[0])*3600 + int(parts[1])*60 + int(parts[2])
            else:
                seek_sec = int(parts[0])*60 + int(parts[1])
            # Seek directly via JS
            page.evaluate(f"document.getElementById('video').currentTime = {seek_sec + 1}")
            time.sleep(1)
            # Also poke the update
            page.evaluate("document.getElementById('video').dispatchEvent(new Event('timeupdate'))")
            time.sleep(0.5)

            print()
            print("=" * 60)
            print(f"MOBILE — AFTER SEEK to {target['startTime']} ({target['location']}, {target['count']} annotations)")
            print("=" * 60)
            state2 = page.evaluate("""() => {
                const loc = document.getElementById('mobile-ann-scene-location');
                const nav = document.getElementById('mobile-ann-nav');
                const counter = document.getElementById('mobile-ann-counter');
                const prev = document.getElementById('mobile-ann-prev');
                const next = document.getElementById('mobile-ann-next');
                const title = document.querySelector('#mobile-ann-body .ann-title');
                return {
                    sceneLocation: loc ? loc.textContent : null,
                    navVisible: nav && !nav.hidden,
                    counter: counter ? counter.textContent : null,
                    annTitle: title ? title.textContent : null,
                    prevDisabled: prev ? prev.disabled : null,
                    nextDisabled: next ? next.disabled : null,
                };
            }""")
            for k, v in state2.items():
                print(f"  {k:<22s}  {v}")

            page.screenshot(path="/Users/ianonuska/macguffans/_after-375-multi.png", full_page=True)

            # Click "next" arrow
            page.evaluate("document.getElementById('mobile-ann-next').click()")
            time.sleep(0.3)
            after_next = page.evaluate("""() => ({
                annTitle: (document.querySelector('#mobile-ann-body .ann-title') || {}).textContent,
                counter: document.getElementById('mobile-ann-counter').textContent,
                prevDisabled: document.getElementById('mobile-ann-prev').disabled,
                nextDisabled: document.getElementById('mobile-ann-next').disabled,
            })""")
            print()
            print("  after click #mobile-ann-next:")
            for k, v in after_next.items():
                print(f"    {k:<20s}  {v}")

            # Click "prev"
            page.evaluate("document.getElementById('mobile-ann-prev').click()")
            time.sleep(0.3)
            after_prev = page.evaluate("""() => ({
                annTitle: (document.querySelector('#mobile-ann-body .ann-title') || {}).textContent,
                counter: document.getElementById('mobile-ann-counter').textContent,
                prevDisabled: document.getElementById('mobile-ann-prev').disabled,
                nextDisabled: document.getElementById('mobile-ann-next').disabled,
            })""")
            print("  after click #mobile-ann-prev:")
            for k, v in after_prev.items():
                print(f"    {k:<20s}  {v}")

        ctx.close()

        # ===== DESKTOP (confirm no regression) =====
        ctx2 = browser.new_context(viewport={"width": 1400, "height": 900})
        page2 = ctx2.new_page()
        page2.goto(URL, wait_until="load", timeout=45000)
        page2.wait_for_selector(".annotation", timeout=15000)
        time.sleep(2)
        print()
        print("=" * 60)
        print("DESKTOP 1400×900 — regression check")
        print("=" * 60)
        desk = page2.evaluate("""() => {
            const ma = document.getElementById('mobile-ann');
            const ss = document.getElementById('sidebar-scroll');
            const sb = document.getElementById('sidebar');
            const annCount = document.querySelectorAll('#sidebar-scroll .annotation').length;
            return {
                mobileAnnDisplay: ma ? getComputedStyle(ma).display : null,
                sidebarScrollDisplay: ss ? getComputedStyle(ss).display : null,
                sidebarWidth: sb ? Math.round(sb.getBoundingClientRect().width) : null,
                desktopAnnotationsRendered: annCount,
            };
        }""")
        for k, v in desk.items():
            print(f"  {k:<26s}  {v}")
        ctx2.close()

        browser.close()


if __name__ == "__main__":
    main()
