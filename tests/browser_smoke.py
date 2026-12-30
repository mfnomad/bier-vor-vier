"""Optional UI smoke check; run after starting the app in demo mode.

Install separately: pip install playwright && playwright install chromium
Run: python tests/browser_smoke.py
"""

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    url = os.environ.get("APP_URL", "http://127.0.0.1:8000")
    screenshot_dir = os.environ.get("SCREENSHOT_DIR")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url, wait_until="networkidle")
        expect(page.locator(".venue-card")).to_have_count(10)
        expect(page.locator(".venue-pin")).to_have_count(10)
        expect(page.locator(".hft-pin")).to_have_text("HFT")
        # The rendered SVG radius has the requested fill color and stays visible.
        expect(page.locator('.leaflet-overlay-pane path[fill="#add8f5"]')).to_be_visible()
        assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
        if screenshot_dir:
            Path(screenshot_dir).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(screenshot_dir) / "desktop.png"), full_page=True)

        page.locator('[data-category="cafe"]').click()
        expect(page.locator(".venue-card")).to_have_count(5)
        page.locator("#outdoor-only").check()
        expect(page.locator(".venue-card")).to_have_count(4)
        page.locator('[data-category="bar"]').click()
        expect(page.locator(".venue-card")).to_have_count(1)
        page.locator("#outdoor-only").uncheck()
        expect(page.locator(".venue-card")).to_have_count(5)
        page.locator('[data-category="all"]').click()
        page.locator(".venue-card").first.click()
        expect(page.locator(".leaflet-popup")).to_be_visible()
        page.locator("#fit-area").click()
        page.locator("#how-button").click()
        expect(page.locator("#info-dialog")).to_be_visible()
        expect(page.locator("#dialog-content")).to_contain_text("radius agent")
        page.keyboard.press("Escape")
        page.locator("#data-button").click()
        expect(page.locator(".source-list a")).to_have_count(10)
        page.keyboard.press("Escape")
        page.locator("#provider").select_option("demo")
        expect(page.locator("#run-button")).to_be_enabled()
        page.locator("#run-button").click()
        expect(page.locator("#run-state")).to_have_text("Demo complete")
        expect(page.locator("#run-summary")).to_contain_text("10 of 10")
        expect(page.locator("#run-summary")).to_contain_text("No LLM was used")
        page.locator("#activity summary").click()
        expect(page.locator("#event-list li")).to_have_count(3)
        expect(page.locator("#error")).to_be_hidden()

        for width, height in [(1024, 850), (768, 1024), (390, 844), (360, 800)]:
            page.set_viewport_size({"width": width, "height": height})
            expect(page.locator("#map")).to_be_visible()
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth"), width
            if screenshot_dir:
                page.screenshot(
                    path=str(Path(screenshot_dir) / f"viewport-{width}.png"), full_page=True
                )
        assert not errors, errors
        browser.close()
    print("Browser smoke passed: map, filters, popups, sources, demo run and 5 layouts.")


if __name__ == "__main__":
    main()
