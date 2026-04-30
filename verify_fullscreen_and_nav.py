"""Three last verifications:
  1. Scroll the mobile sidebar to show the prev/next nav arrows + screenshot
  2. Click the fullscreen button and observe what happens
  3. Re-screenshot initial mobile state into a taller viewport to show everything on one frame
"""
import time
from playwright.sync_api import sync_playwright

URL = "http://localhost:8765/watch.html?film=sherlock-jr"


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # --- 1. Tall viewport so everything fits above the fold ---
        ctx = browser.new_context(
            viewport={"width": 375, "height": 1100},  # taller to fit the nav
            device_scale_factor=2,
            has_touch=True,
            is_mobile=True,
            user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1",
        )
        page = ctx.new_page()
        page.goto(URL, wait_until="load", timeout=45000)
        page.wait_for_selector("#sidebar-scroll", state="attached", timeout=15000)
        time.sleep(4)
        # force multi-ann scene
        page.evaluate("document.getElementById('video').currentTime = 1")
        page.evaluate("document.getElementById('video').dispatchEvent(new Event('timeupdate'))")
        time.sleep(0.8)
        # screenshot the whole taller viewport
        page.screenshot(path="/Users/ianonuska/macguffans/_after-tall.png", full_page=False)
        print("saved _after-tall.png")

        # --- 2. Verify nav elements are rendered + visible ---
        nav_info = page.evaluate("""() => {
            const nav = document.getElementById('mobile-ann-nav');
            const prev = document.getElementById('mobile-ann-prev');
            const next = document.getElementById('mobile-ann-next');
            const counter = document.getElementById('mobile-ann-counter');
            const rect = e => e ? { x: Math.round(e.getBoundingClientRect().x), y: Math.round(e.getBoundingClientRect().y), w: Math.round(e.getBoundingClientRect().width), h: Math.round(e.getBoundingClientRect().height) } : null;
            return {
                navHidden: nav ? nav.hidden : null,
                navDisplay: nav ? getComputedStyle(nav).display : null,
                navRect: rect(nav),
                prevRect: rect(prev),
                nextRect: rect(next),
                counterText: counter ? counter.textContent : null,
                prevDisabled: prev ? prev.disabled : null,
                nextDisabled: next ? next.disabled : null,
            };
        }""")
        print()
        print("NAV ELEMENT STATE (multi-annotation scene):")
        for k, v in nav_info.items():
            print(f"  {k:<18s}  {v}")

        # --- 3. Fullscreen button wiring test ---
        # Chromium allows requestFullscreen from a user gesture. Install a
        # probe that records which code path the button handler took.
        page.evaluate("""() => {
            window.__fsLog = [];
            const origReq = Element.prototype.requestFullscreen;
            const origWebkit = Element.prototype.webkitRequestFullscreen;
            Element.prototype.requestFullscreen = function() {
                window.__fsLog.push('requestFullscreen called on ' + (this.id || this.tagName));
                // Return a rejected promise so we don't actually enter fullscreen
                // (headless Chromium allows it but the screenshot would be different)
                return Promise.reject(new Error('test-reject'));
            };
            if (origWebkit) {
                Element.prototype.webkitRequestFullscreen = function() {
                    window.__fsLog.push('webkitRequestFullscreen called on ' + (this.id || this.tagName));
                };
            }
            // Probe video.webkitEnterFullscreen if it existed
            const v = document.getElementById('video');
            if (v) {
                v.webkitEnterFullscreen = function() {
                    window.__fsLog.push('video.webkitEnterFullscreen called');
                };
            }
        }""")
        # Make sure controls are visible (they auto-hide on mobile)
        page.evaluate("""() => {
            const c = document.getElementById('player-controls');
            if (c) { c.classList.remove('hidden'); c.style.zIndex = '999'; }
        }""")
        time.sleep(0.1)
        page.click("#fullscreen-btn", force=True)
        time.sleep(0.3)
        fs_log = page.evaluate("window.__fsLog")
        print()
        print("FULLSCREEN BUTTON CLICK LOG:")
        for entry in fs_log:
            print(f"  → {entry}")
        if not fs_log:
            print("  (no API calls recorded — bug?)")

        ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
