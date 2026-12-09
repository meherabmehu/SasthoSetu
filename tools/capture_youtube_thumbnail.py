from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
html = ROOT / "artifacts" / "youtube" / "thumbnail.html"
output = ROOT / "artifacts" / "youtube" / "SasthoSetu_YouTube_Thumbnail.png"

with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
    page.goto(html.as_uri(), wait_until="load")
    page.screenshot(path=str(output))
    browser.close()
