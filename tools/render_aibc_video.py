"""Render the rulebook-compliant SasthoSetu AIBC 2026 submission MP4.

Inputs are screenshots captured from the deployed Render app and a neural TTS
voice track. The narration makes no outcome or clinical-validity claim beyond
what the deployed prototype demonstrates.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "aibc-video"
SCREENS = OUT / "screens"
NARRATION = OUT / "narration.txt"
AUDIO = OUT / "narration-neural.mp3"
VIDEO = OUT / "SasthoSetu_AIBC_2026_180s.mp4"

# Seven visual timings total exactly three minutes. The voice has a small
# natural pause at the end rather than speeding through safety disclosures.
SCENES = [
    ("01-presenter-problem.png", 30),
    ("02-presenter-solution.png", 30),
    ("03-live-triage-start.png", 20),
    ("04-live-triage-result.png", 20),
    ("05-live-triage-sources.png", 20),
    ("06-presenter-ai.png", 30),
    ("07-presenter-impact.png", 30),
]

TEXT = """In Bangladesh, a person with chest pain, fever, or breathing difficulty may not know whether to stay home, find a clinician, or travel immediately. Distance, low bandwidth, language and fragmented care make that decision harder. SasthoSetu is built for this first moment: safe care navigation in Bangla, Banglish and English. It does not claim to diagnose. It helps a person reach the right level of care, with a clinician in the loop.

Our difference is a safety-first pathway, not a generic chatbot. SasthoSetu combines multilingual symptom understanding with deterministic red-flag rules. A rule can escalate an urgent case, but machine learning or an LLM can never downgrade it. The patient receives a clear pathway, source-grounded information, and a route to verified clinical workflows. It is mobile-friendly, low-bandwidth oriented, and keeps consent and privacy in the design.

Here is the deployed flow. A Bangla symptom description is entered into the live triage interface. The safety layer is designed to detect critical symptoms and prioritize emergency referral rather than offer false reassurance. The user can see the care-navigation interface, its safety messaging, and the next steps toward verified care.

The result is explainable. The workflow shows the safety pathway from language input through red-flag rules, calibrated ML confidence, and WHO source retrieval. Source cards are references for clinician review, not generated treatment advice.

From there, the same workflow can connect to verified doctor matching, booking, consent-controlled records, and signed prescriptions. This demo explicitly labels sandbox payments, non-live capacity, and historical surveillance.

Technically, SasthoSetu is AI-native end to end. A constrained LLM maps free text only to a closed symptom vocabulary after PII redaction. Deterministic rules form the safety graph. Calibrated ML supports confidence, and retrieval uses curated WHO primary sources. Image screening is research-demo only, with quality checks and clinician-review language. The deployed system records de-identified inference health signals, release status, and operational alerts.

Our next step is not to overclaim. We will run a consented clinician usability pilot, measure pathway completion, clinician agreement and emergency false negatives, and add legally sourced local data only with governance approval. SasthoSetu’s value is practical: helping more people reach appropriate care sooner, while keeping clinical judgment, privacy and data sovereignty central. We are building CareAnywhere from Bangladesh for low-resource settings everywhere."""


def ffmpeg() -> str:
    package_root = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Packages"
    candidates = list(package_root.glob("Gyan.FFmpeg.Essentials_*/*/bin/ffmpeg.exe"))
    if not candidates:
        raise FileNotFoundError("FFmpeg Essentials is not installed")
    return str(candidates[0])


def run(command: list[str]) -> None:
    print("Running:", command[0])
    subprocess.run(command, check=True, cwd=ROOT)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    missing = [name for name, _ in SCENES if not (SCREENS / name).exists()]
    if missing:
        raise FileNotFoundError(f"Missing captured screen(s): {', '.join(missing)}")
    NARRATION.write_text(TEXT, encoding="utf-8")
    # Azure Edge's public neural endpoint is more reliable for short requests.
    # Generate the seven timed narration blocks independently, then concatenate
    # without re-encoding. This also makes a single failed request recoverable.
    audio_parts: list[Path] = []
    for index, paragraph in enumerate(TEXT.split("\n\n"), start=1):
        part = OUT / f"narration-{index:02d}.mp3"
        if not part.exists() or part.stat().st_size == 0:
            run([
                str(ROOT / ".venv" / "Scripts" / "edge-tts.exe"),
                "--voice", "en-US-AvaMultilingualNeural", "--rate", "+18%",
                "--text", paragraph, "--write-media", str(part),
            ])
        audio_parts.append(part)
    concat_list = OUT / "audio-concat.txt"
    concat_list.write_text("".join(f"file '{part.name}'\n" for part in audio_parts), encoding="utf-8")
    run([ffmpeg(), "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(AUDIO)])

    command = [ffmpeg(), "-y"]
    for filename, seconds in SCENES:
        command.extend(["-loop", "1", "-t", str(seconds), "-i", str(SCREENS / filename)])
    command.extend(["-i", str(AUDIO)])
    filters = ";".join(
        f"[{index}:v]scale=1920:1080:force_original_aspect_ratio=decrease,"
        f"pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x071e2d,fps=30[v{index}]"
        for index in range(len(SCENES))
    )
    filters += ";" + "".join(f"[v{index}]" for index in range(len(SCENES))) + f"concat=n={len(SCENES)}:v=1:a=0[v]"
    command.extend([
        "-filter_complex", filters, "-map", "[v]", "-map", f"{len(SCENES)}:a",
        "-af", "apad", "-t", "180", "-c:v", "libx264", "-preset", "medium",
        "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", str(VIDEO),
    ])
    run(command)
    run([ffmpeg(), "-v", "error", "-i", str(VIDEO), "-f", "null", "-"])
    print(VIDEO)


if __name__ == "__main__":
    main()
