"""Capture auditable screenshots from the deployed AIBC demo flow.

The resulting images are used by the submission-video renderer.  They are
captured from the public Render deployment rather than mocked in an editor.
"""

from pathlib import Path
import os

from playwright.sync_api import sync_playwright


BASE_URL = "https://sasthosetu.onrender.com"
OUT = Path("artifacts/aibc-video/screens")


def snap(page, name: str) -> None:
    page.screenshot(path=str(OUT / f"{name}.png"), full_page=False)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        page.goto(f"{BASE_URL}/aibc-video.html", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(1_000)
        snap(page, "01-presenter-problem")

        page.locator("#next").click()
        snap(page, "02-presenter-solution")

        # Sign in with a caller-provided demo account. Credentials are never
        # rendered in a screenshot and stay inside this temporary browser.
        email = os.environ.get("AIBC_DEMO_EMAIL")
        password = os.environ.get("AIBC_DEMO_PASSWORD")
        if not email or not password:
            raise RuntimeError("Set AIBC_DEMO_EMAIL and AIBC_DEMO_PASSWORD before capture")
        page.goto(f"{BASE_URL}/login.html", wait_until="domcontentloaded", timeout=90_000)
        page.locator("#loginEmail").fill(email)
        page.locator("#loginPassword").fill(password)
        page.locator("#loginBtn").click()
        page.wait_for_timeout(2_500)

        page.goto(f"{BASE_URL}/triage.html", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(1_000)
        snap(page, "03-live-triage-start")

        textarea = page.locator("textarea").first
        textarea.fill("বুকে ব্যথা ও শ্বাস নিতে কষ্ট হচ্ছে")
        # Use the stable element id: the label is localised to Bangla.
        page.locator("#submitBtn").click(force=True, timeout=5_000)
        page.wait_for_timeout(5_000)
        snap(page, "04-live-triage-result")

        page.evaluate("window.scrollTo(0, document.body.scrollHeight * 0.58)")
        page.wait_for_timeout(500)
        snap(page, "05-live-triage-sources")

        page.goto(f"{BASE_URL}/aibc-video.html", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(1_000)
        page.locator("#next").click(click_count=3)
        snap(page, "06-presenter-ai")
        page.locator("#next").click()
        snap(page, "07-presenter-impact")
        browser.close()


if __name__ == "__main__":
    main()
