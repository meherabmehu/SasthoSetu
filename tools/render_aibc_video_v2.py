"""Render the improved AIBC video with animated scenarios and live demo."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "aibc-video"
SCREENS = OUT / "screens"
ASSETS = ROOT / "frontend" / "assets" / "images" / "aibc-video"
VIDEO = OUT / "SasthoSetu_AIBC_2026_180s_v2.mp4"
AUDIO = OUT / "narration-v2-neural.mp3"

SCENES = [
    (ASSETS / "rural-problem-v1.png", 10, "THE PROBLEM"),
    (ASSETS / "rural-problem-flood-v1.png", 10, "DISTANCE AND DELAY"),
    (ASSETS / "rural-problem-v1.png", 10, "LANGUAGE AND UNCERTAINTY"),
    (ASSETS / "rural-solution-v1.png", 10, "THE SOLUTION"),
    (ASSETS / "rural-solution-bangla-v1.png", 10, "BANGLA FIRST NAVIGATION"),
    (ASSETS / "rural-solution-v1.png", 10, "HUMAN SUPPORT"),
    (SCREENS / "03-live-triage-start.png", 15, "LIVE DEMO: INPUT"),
    (SCREENS / "04-live-triage-result.png", 15, "LIVE DEMO: SAFETY OUTPUT"),
    (SCREENS / "05-live-triage-sources.png", 15, "LIVE DEMO: EXPLAINABILITY"),
    (SCREENS / "02-presenter-solution.png", 15, "LIVE DEMO: CARE HANDOFF"),
    (SCREENS / "08-ai-system-flow.png", 15, "AI APPROACH"),
    (SCREENS / "06-presenter-ai.png", 15, "AI APPROACH: SAFETY FIRST"),
    (ASSETS / "rural-future-v1.png", 10, "FUTURE IMPACT"),
    (ASSETS / "rural-future-v1.png", 10, "MEASURE BEFORE SCALE"),
    (SCREENS / "07-presenter-impact.png", 10, "CAREANYWHERE"),
]

NARRATION = [
    "In rural Bangladesh, the first health-care decision can begin in uncertainty. A family may face chest pain, fever, or breathing difficulty while distance, monsoon travel, low bandwidth, and language make the next step unclear. The real user is not looking for an autonomous diagnosis. They need a clear, safe answer to one question: should they self-care, contact a clinician, or seek urgent help?",
    "SasthoSetu is Bangla-first, AI-assisted care navigation for that first moment. A person can write or speak in Bangla, Banglish, or English. The system turns free text into an explainable care pathway, while a human and clinician remain in the loop. Our differentiation is simple: safety rules can escalate an urgent case, but an AI model can never downgrade that escalation.",
    "Here is the deployed prototype. The user enters a Bangla symptom description. The live flow returns a safe next-care pathway, clear warning language, and source cards for clinician review. It then connects to verified doctor matching, booking, consent-controlled records, and signed prescriptions. The demo labels sandbox payments, non-live capacity, and historical surveillance honestly. This is a practical workflow demonstration, not a claim of clinical validation.",
    "The AI design is native to the workflow. First, a constrained LLM redacts PII and normalises Bangla, Banglish, or English input into a closed symptom vocabulary. Next, deterministic red-flag rules form the safety graph. Calibrated ML supports confidence, while curated WHO primary sources power retrieval for clinician references. The output is explainable: a safe next step, the reason, and sources. The invariant is strict: LLM or ML scores never override an emergency rule.",
    "Our future is accountable scale, not overclaiming. We will run a consented clinician usability pilot and measure pathway completion, clinician agreement, emergency false negatives, and Bangla-language task success. We will add legally sourced local data only with governance approval. SasthoSetu aims to help more people reach appropriate care sooner, while protecting privacy, keeping clinical judgment central, and building CareAnywhere from Bangladesh for low-resource settings everywhere.",
]


def tool(name: str) -> str:
    root = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Packages"
    found = list(root.glob(f"Gyan.FFmpeg.Essentials_*/**/bin/{name}.exe"))
    if not found:
        raise FileNotFoundError(f"{name} not found")
    return str(found[0])


def run(command: list[str]) -> None:
    subprocess.run(command, cwd=ROOT, check=True)


def main() -> None:
    missing = [str(path) for path, _, _ in SCENES if not path.exists()]
    if missing:
        raise FileNotFoundError("Missing visual asset(s): " + ", ".join(missing))
    OUT.mkdir(parents=True, exist_ok=True)
    ffmpeg = tool("ffmpeg")
    parts: list[Path] = []
    for index, text in enumerate(NARRATION, start=1):
        part = OUT / f"narration-v2-{index}.mp3"
        if not part.exists() or part.stat().st_size == 0:
            run([str(ROOT / ".venv" / "Scripts" / "edge-tts.exe"), "--voice", "en-US-AvaMultilingualNeural", "--rate", "+8%", "--text", text, "--write-media", str(part)])
        parts.append(part)
    manifest = OUT / "audio-v2-concat.txt"
    manifest.write_text("".join(f"file '{part.name}'\n" for part in parts), encoding="utf-8")
    run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(manifest), "-c", "copy", str(AUDIO)])

    command = [ffmpeg, "-y"]
    # A single still frame is intentionally expanded by zoompan below.  Do not
    # loop the PNG input here: that would make zoompan expand every repeated
    # source frame and prevent concat from reaching later scenarios.
    for path, _duration, _ in SCENES:
        command.extend(["-i", str(path)])
    command.extend(["-i", str(AUDIO)])
    chains = []
    for index, (_, duration, title) in enumerate(SCENES):
        frames = duration * 30
        safe_title = title.replace("'", "").replace(":", r"\:")
        chains.append(
            f"[{index}:v]scale=2050:1154:force_original_aspect_ratio=increase,"
            f"crop=1920:1080,zoompan=z='min(zoom+0.00035,1.10)':d={frames}:s=1920x1080:fps=30,"
            f"drawtext=text='{safe_title}':x=72:y=66:fontsize=38:fontcolor=white:"
            f"box=1:boxcolor=0x071e2d@0.78:boxborderw=16[v{index}]"
        )
    filters = ";".join(chains) + ";" + "".join(f"[v{i}]" for i in range(len(SCENES))) + f"concat=n={len(SCENES)}:v=1:a=0[v]"
    command.extend([
        "-filter_complex", filters, "-map", "[v]", "-map", f"{len(SCENES)}:a", "-af", "apad", "-t", "180",
        "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(VIDEO),
    ])
    run(command)
    run([ffmpeg, "-v", "error", "-i", str(VIDEO), "-f", "null", "-"])
    print(VIDEO)


if __name__ == "__main__":
    main()
