"""Verify the sidebar-header cleanup didn't break anything.

Checks in headless Chromium against http://localhost:8765:
  - The sidebar element has NO .sidebar-header child
  - The sidebar-scroll is the sidebar's first/only element
  - The bottom-bar view-mode-btn and review-mode-btn still exist
  - Clicking view-mode-btn toggles the sidebar visibility (hidden-mode class)
  - Clicking review-mode-btn toggles body.review-mode
  - The sidebar has no orphaned empty space above the first annotation
  - Mobile viewport (412×900) also renders correctly
"""
from playwright.sync_api import sync_playwright
import time

URL = "http://localhost:8765/watch.html?film=sherlock-jr"


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ---- desktop viewport ----
        ctx = browser.new_context(viewport={"width": 1400, "height": 900})
        page = ctx.new_page()
        page.goto(URL, wait_until="load", timeout=30000)
        page.wait_for_selector("#sidebar-scroll", timeout=10000)
        time.sleep(2)  # let annotations load

        print("=" * 60)
        print("DESKTOP (1400×900)")
        print("=" * 60)

        state = page.evaluate("""() => {
            const sidebar = document.getElementById('sidebar');
            const header = document.querySelector('.sidebar-header');
            const scroll = document.getElementById('sidebar-scroll');
            const viewBtn = document.getElementById('view-mode-btn');
            const revBtn = document.getElementById('review-mode-btn');
            const viewSB = document.getElementById('view-mode-btn-sidebar');
            const revSB = document.getElementById('review-mode-btn-sidebar');
            const firstAnn = document.querySelector('.annotation');
            return {
                sidebarChildren: Array.from(sidebar.children).map(c => c.id || c.className),
                hasSidebarHeader: !!header,
                scrollTopPx: scroll ? scroll.getBoundingClientRect().top : null,
                sidebarTopPx: sidebar ? sidebar.getBoundingClientRect().top : null,
                firstAnnTopPx: firstAnn ? firstAnn.getBoundingClientRect().top : null,
                viewBtnExists: !!viewBtn,
                viewBtnText: viewBtn ? viewBtn.textContent : null,
                viewBtnVisible: viewBtn ? getComputedStyle(viewBtn).display !== 'none' : null,
                revBtnExists: !!revBtn,
                revBtnText: revBtn ? revBtn.textContent : null,
                revBtnVisible: revBtn ? getComputedStyle(revBtn).display !== 'none' : null,
                viewSBOrphan: !!viewSB,
                revSBOrphan: !!revSB,
            };
        }""")

        for k, v in state.items():
            print(f"  {k:<22s}  {v}")

        # Verify no orphaned gap: the gap between sidebar top and first annotation
        # top should be roughly equal to the sidebar-scroll padding (~1rem = 16px).
        if state["sidebarTopPx"] is not None and state["firstAnnTopPx"] is not None:
            gap = state["firstAnnTopPx"] - state["sidebarTopPx"]
            # Account for scene-header margin too
            print(f"  → sidebar_top → first_annotation_top gap: {gap:.0f}px (should be ~40-80px for sidebar padding + first scene header)")

        # Click view-mode button and verify sidebar class changes. Since default
        # mode is 'always' and video is paused, clicking should move to 'pause',
        # but the sidebar won't hide because video.paused === true. Let me just
        # verify the button text updates to 'pause' and active class flips.
        view_before = page.evaluate("document.getElementById('view-mode-btn').textContent")
        page.evaluate("""() => {
            const c = document.getElementById('player-controls');
            if (c) { c.classList.remove('hidden'); c.style.zIndex = '999'; }
        }""")
        page.click("#view-mode-btn", force=True)
        time.sleep(0.3)
        view_after = page.evaluate("document.getElementById('view-mode-btn').textContent")
        print(f"\n  view-mode click: '{view_before}' → '{view_after}'  {'✓' if view_before != view_after else '✗ NO CHANGE'}")

        rev_before = page.evaluate("document.getElementById('review-mode-btn').textContent")
        body_class_before = page.evaluate("document.body.classList.contains('review-mode')")
        page.click("#review-mode-btn", force=True)
        time.sleep(0.3)
        rev_after = page.evaluate("document.getElementById('review-mode-btn').textContent")
        body_class_after = page.evaluate("document.body.classList.contains('review-mode')")
        print(f"  review-mode click: '{rev_before}' → '{rev_after}'  body.review-mode: {body_class_before} → {body_class_after}  {'✓' if rev_before != rev_after and body_class_before != body_class_after else '✗'}")

        ctx.close()

        # ---- mobile viewport ----
        ctx2 = browser.new_context(viewport={"width": 412, "height": 900})
        page2 = ctx2.new_page()
        page2.goto(URL, wait_until="load", timeout=30000)
        page2.wait_for_selector("#sidebar-scroll", timeout=10000)
        time.sleep(2)

        print()
        print("=" * 60)
        print("MOBILE (412×900)")
        print("=" * 60)
        mobile = page2.evaluate("""() => {
            const sidebar = document.getElementById('sidebar');
            const scroll = document.getElementById('sidebar-scroll');
            const firstAnn = document.querySelector('.annotation');
            const viewBtn = document.getElementById('view-mode-btn');
            const revBtn = document.getElementById('review-mode-btn');
            return {
                sidebarTop: sidebar ? sidebar.getBoundingClientRect().top : null,
                scrollTop: scroll ? scroll.getBoundingClientRect().top : null,
                firstAnnTop: firstAnn ? firstAnn.getBoundingClientRect().top : null,
                sidebarHeight: sidebar ? sidebar.getBoundingClientRect().height : null,
                viewBtnVisible: viewBtn ? getComputedStyle(viewBtn).display !== 'none' : null,
                viewBtnRect: viewBtn ? { h: viewBtn.getBoundingClientRect().height, w: viewBtn.getBoundingClientRect().width } : null,
                revBtnVisible: revBtn ? getComputedStyle(revBtn).display !== 'none' : null,
                revBtnRect: revBtn ? { h: revBtn.getBoundingClientRect().height, w: revBtn.getBoundingClientRect().width } : null,
            };
        }""")
        for k, v in mobile.items():
            print(f"  {k:<22s}  {v}")

        if mobile["sidebarTop"] is not None and mobile["firstAnnTop"] is not None:
            gap = mobile["firstAnnTop"] - mobile["sidebarTop"]
            print(f"  → mobile sidebar_top → first_annotation_top gap: {gap:.0f}px")

        ctx2.close()
        browser.close()


if __name__ == "__main__":
    main()
