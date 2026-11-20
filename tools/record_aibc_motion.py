"""Record animated local AIBC scenes for the presentation video."""

from pathlib import Path

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "aibc-video" / "motion"


def record(page_path: str, output_name: str, seconds: int) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        context = browser.new_context(
            viewport={"width": 1920, "height": 1080},
            record_video_dir=str(OUT), record_video_size={"width": 1920, "height": 1080},
        )
        page = context.new_page()
        page.goto((ROOT / "frontend" / page_path).as_uri(), wait_until="load")
        page.wait_for_timeout(seconds * 1000)
        video = page.video
        context.close()
        browser.close()
        assert video is not None
        video.path().rename(OUT / output_name)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    record("aibc-cartoon-problem.html", "cartoon-problem.webm", 30)
    record("aibc-cartoon-solution.html", "cartoon-solution.webm", 30)
    record("aibc-ai-animated.html", "ai-native-pipeline.webm", 30)
    record("aibc-future-impact.html", "future-impact.webm", 30)


if __name__ == "__main__":
    main()
