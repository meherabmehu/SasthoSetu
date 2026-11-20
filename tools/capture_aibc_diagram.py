"""Capture the local AI-system diagram at video resolution."""

from pathlib import Path

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts" / "aibc-video" / "screens" / "08-ai-system-flow.png"


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        page.goto((ROOT / "frontend" / "aibc-ai-flow.html").as_uri(), wait_until="load")
        page.screenshot(path=str(OUTPUT))
        page.goto((ROOT / "frontend" / "aibc-ai-governance.html").as_uri(), wait_until="load")
        page.screenshot(path=str(OUTPUT.with_name("09-ai-governance.png")))
        page.goto((ROOT / "frontend" / "aibc-future-impact.html").as_uri(), wait_until="load")
        page.screenshot(path=str(OUTPUT.with_name("10-future-impact.png")))
        browser.close()


if __name__ == "__main__":
    main()
