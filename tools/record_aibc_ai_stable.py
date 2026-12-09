"""Record only the stable, sequential AI approach scene."""

from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "aibc-video" / "motion"

with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge", headless=True)
    context = browser.new_context(
        viewport={"width": 1920, "height": 1080},
        record_video_dir=str(OUT),
        record_video_size={"width": 1920, "height": 1080},
    )
    page = context.new_page()
    page.goto((ROOT / "frontend" / "aibc-ai-animated.html").as_uri(), wait_until="load")
    page.wait_for_timeout(30_000)
    video = page.video
    context.close()
    browser.close()
    assert video is not None
    target = OUT / "ai-native-stable.webm"
    if target.exists():
        target.unlink()
    video.path().rename(target)
