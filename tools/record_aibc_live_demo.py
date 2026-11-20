"""Record a normal-speed, credential-free interaction with the deployed app."""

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
        # Credentials are used only in an unrecorded context.
        auth = browser.new_context(viewport={"width": 1920, "height": 1080})
        page = auth.new_page()
        page.goto(f"{BASE_URL}/login.html", wait_until="domcontentloaded", timeout=90_000)
        page.locator("#loginEmail").fill(email)
        page.locator("#loginPassword").fill(password)
        page.locator("#loginBtn").click()
        page.wait_for_function("localStorage.getItem('sasthosetu.token') !== null", timeout=20_000)
        page.wait_for_timeout(1_000)
        page = auth.pages[-1]
        page.wait_for_load_state("domcontentloaded")
        # The recorded context needs the same profile cache as the authenticated
        # browser. Without it Chrome renders the short guest navigation even
        # though a token exists, hiding the product's patient feature links.
        profile = page.evaluate("""async () => {
          const token = localStorage.getItem('sasthosetu.token');
          const response = await fetch('/api/v1/auth/me', {
            headers: { Authorization: `Bearer ${token}` }, credentials: 'same-origin'
          });
          if (!response.ok) throw new Error(`profile fetch failed: ${response.status}`);
          return await response.json();
        }""")
        page.evaluate("profile => localStorage.setItem('sasthosetu.user', JSON.stringify(profile))", profile)
        state = auth.storage_state()
        auth.close()

        context = browser.new_context(
            viewport={"width": 1920, "height": 1080}, storage_state=state,
            record_video_dir=str(OUT), record_video_size={"width": 1920, "height": 1080},
        )
        page = context.new_page()
        page.goto(f"{BASE_URL}/triage.html", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(3_000)
        page.locator("#symptoms").click()
        symptom_text = "\u09ac\u09c1\u0995\u09c7 \u09ac\u09cd\u09af\u09a5\u09be \u0993 \u09b6\u09cd\u09ac\u09be\u09b8 \u09a8\u09bf\u09a4\u09c7 \u0995\u09b7\u09cd\u099f \u09b9\u099a\u09cd\u099b\u09c7"
        page.locator("#symptoms").press_sequentially(symptom_text, delay=75)
        page.wait_for_timeout(2_000)
        page.locator("#submitBtn").click(force=True)
        page.locator("#result .severity-banner").wait_for(state="visible", timeout=20_000)
        page.wait_for_timeout(4_000)
        page.locator("#result").scroll_into_view_if_needed()
        page.mouse.wheel(0, 650)
        page.wait_for_timeout(5_000)
        # Continue through live handoff screens at ordinary browser speed.
        page.goto(f"{BASE_URL}/hospitals.html?emergency=1", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(6_000)
        page.mouse.wheel(0, 420)
        page.wait_for_timeout(3_000)
        page.goto(f"{BASE_URL}/recommend.html?specialty=Cardiology&urgent=true", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(6_000)
        page.mouse.wheel(0, 420)
        page.wait_for_timeout(3_000)
        # Do not record appointment history: empty/unprovisioned demo accounts
        # can produce a non-demonstrative API error there. The live walkthrough
        # ends on verified doctor matching, which is the relevant handoff.
        page.wait_for_timeout(5_000)
        context.close()
        browser.close()


if __name__ == "__main__":
    main()
