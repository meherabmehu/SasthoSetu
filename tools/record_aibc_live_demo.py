"""Record a real browser interaction against the deployed triage workflow."""

from __future__ import annotations

import os
from pathlib import Path

from playwright.sync_api import sync_playwright


BASE_URL = "https://sasthosetu.onrender.com"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "aibc-video" / "live-demo-recording"


def main() -> None:
    email = os.environ.get("AIBC_DEMO_EMAIL")
    password = os.environ.get("AIBC_DEMO_PASSWORD")
    if not email or not password:
        raise RuntimeError("Set AIBC_DEMO_EMAIL and AIBC_DEMO_PASSWORD for this one-time capture")
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        # Authenticate outside the recorded context, so credentials and tokens
        # can never appear in the exported demo footage.
        auth = browser.new_context(viewport={"width": 1280, "height": 720})
        page = auth.new_page()
        page.goto(f"{BASE_URL}/login.html", wait_until="domcontentloaded", timeout=90_000)
        page.locator("#loginEmail").fill(email)
        page.locator("#loginPassword").fill(password)
        page.locator("#loginBtn").click()
        page.wait_for_function("localStorage.getItem('sasthosetu.token') !== null", timeout=20_000)
        state = auth.storage_state()
        auth.close()
        context = browser.new_context(
            viewport={"width": 1280, "height": 720}, storage_state=state,
            record_video_dir=str(OUT), record_video_size={"width": 1280, "height": 720},
        )
        page = context.new_page()
        page.goto(f"{BASE_URL}/triage.html", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(1_000)
        page.locator("#symptoms").click()
        page.locator("#symptoms").press_sequentially("বুকে ব্যথা ও শ্বাস নিতে কষ্ট হচ্ছে", delay=55)
        page.wait_for_timeout(600)
        page.locator("#submitBtn").click(force=True)
        page.locator("#result .severity-banner").wait_for(state="visible", timeout=20_000)
        page.wait_for_timeout(3_000)
        page.locator("#result").scroll_into_view_if_needed()
        page.mouse.wheel(0, 540)
        page.wait_for_timeout(2_000)
        context.close()
        browser.close()


if __name__ == "__main__":
    main()
