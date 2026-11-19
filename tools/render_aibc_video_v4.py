"""Rulebook-cut video: 5 synchronised sections, no timer and no slow motion."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "aibc-video"
ASSET = ROOT / "frontend" / "assets" / "images" / "aibc-video"
SCREEN = OUT / "screens"
LIVE_DIR = OUT / "live-demo-recording"
FINAL = OUT / "SasthoSetu_AIBC_2026_180s_sync.mp4"

SECTIONS = [
    "In Bangladesh, a health concern can become a difficult first decision. A family may face chest pain, fever, or breathing difficulty while distance, flooded travel routes, low bandwidth, and language make the next step unclear. Our users are patients and families, especially outside urban care centres. They do not need an autonomous diagnosis. They need a safe, understandable answer: self-care, clinician contact, or emergency help. Delayed or wrong first decisions can turn a manageable situation into a crisis.",
    "SasthoSetu is a Bangla-first, AI-assisted care navigation service for that first moment. A person can write or speak Bangla, Banglish, or English. The system turns their concern into an explainable next-care pathway, while people and clinicians remain central. Unlike a generic chatbot, deterministic safety rules can escalate an urgent case, and an LLM or ML score can never downgrade that rule. The design is mobile-friendly and low-bandwidth aware, with consent and privacy built into the workflow.",
    "Now, the real deployed demo. We type a Bangla symptom description and submit it. The system returns an urgent pathway with clear warning language, a stated reason, and clinician-review references. This is decision support, not diagnosis; it is designed to direct a concerning case toward urgent care instead of false reassurance. The interaction on screen is the deployed product running normally, not a mock screen or a scripted image.",
    "From that real result, we move through emergency hospital discovery, doctor matching, booking and appointment workflows. Beyond this core demo, the platform includes consent-controlled records, signed prescriptions, multilingual interfaces, provider readiness checks, operations monitoring, and sandbox payment scaffolding. The demo does not pretend that payment, SMS, IVR, bed capacity, or every provider integration is live. Those capabilities remain clearly labelled until validated live partners are connected.",
    "This is the AI-native system flow. First, a constrained LLM removes personally identifying information and normalises Bangla, Banglish, or English free text into a closed symptom vocabulary. Next, deterministic red-flag rules form a safety graph. Calibrated machine learning supports confidence. Curated World Health Organization primary sources support retrieval for clinician review. The output explains the next step, why it was selected, and relevant sources. The safety invariant is strict: neither LLM nor ML may override an emergency escalation.",
    "Our next step is accountable scale. We will run a consented clinician usability pilot and measure pathway completion, clinician agreement, emergency false negatives, and Bangla-language task success. We actively searched for local real-world data; where complete local datasets were unavailable, the current prototype uses legally accessible online and curated reference data. This includes trusted global health guidance and properly documented open sources, not invented patient outcomes. With governed, consented local data from relevant partners, evaluation, local-language coverage, and contextual performance can become smoother and stronger. SasthoSetu aims to help more people reach appropriate care sooner, while protecting privacy and keeping clinical judgment central.",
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
    live = max(LIVE_DIR.glob("*.webm"), key=lambda path: path.stat().st_mtime)
    # Each 30-second chapter has a separate TTS track. Audio is padded only
    # after its narration, never before it; no later chapter can drift.
    parts: list[Path] = []
    for index, narration in enumerate(SECTIONS, 1):
        part = OUT / f"sync-narration-{index}.mp3"
        if not part.exists() or part.stat().st_size == 0:
            run([str(ROOT / ".venv" / "Scripts" / "edge-tts.exe"), "--voice", "en-US-AvaMultilingualNeural", "--rate", "+14%", "--text", narration, "--write-media", str(part)])
        parts.append(part)
    ffmpeg = tool("ffmpeg")
    audio_inputs = []
    for part in parts:
        audio_inputs.extend(["-i", str(part)])
    # Adjust each chapter minutely to exactly 30s, rather than filling the end
    # with silence. This keeps narration present throughout all 180 seconds.
    ffprobe = tool("ffprobe")
    durations = [float(subprocess.check_output(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nokey=1:noprint_wrappers=1", str(part)],
        text=True).strip()) for part in parts]
    audio_filters = ";".join(
        f"[{index}:a]atempo={duration / 30:.6f},atrim=duration=30,asetpts=PTS-STARTPTS[a{index}]"
        for index, duration in enumerate(durations)
    ) + ";" + "".join(f"[a{index}]" for index in range(6)) + "concat=n=6:v=0:a=1[a]"

    visuals = [
        ASSET / "rural-problem-v1.png", ASSET / "rural-problem-flood-v1.png",
        ASSET / "rural-solution-v1.png", ASSET / "rural-solution-bangla-v1.png",
        SCREEN / "08-ai-system-flow.png", SCREEN / "09-ai-governance.png",
        ASSET / "rural-future-v1.png", SCREEN / "07-presenter-impact.png",
    ]
    missing = [str(path) for path in [*visuals, live, *parts] if not path.exists()]
    if missing:
        raise FileNotFoundError("Missing asset(s): " + ", ".join(missing))
    command = [ffmpeg, "-y"]
    command.extend(audio_inputs)
    for image in visuals[:4]:
        command.extend(["-i", str(image)])
    command.extend(["-i", str(live)])
    for image in visuals[4:]:
        command.extend(["-i", str(image)])

    # Input 6 onward: 4 stills (15s each), then real-time 42.88s demo plus
    # a non-slow freeze-frame hold, then four more distinct stills (15s each).
    chains = [audio_filters]
    for source in range(6, 10):
        out = source - 6
        chains.append(
            f"[{source}:v]scale=2050:1154:force_original_aspect_ratio=increase,crop=1920:1080,"
            f"zoompan=z='min(zoom+0.00040,1.11)':d=450:s=1920x1080:fps=30[v{out}]"
        )
    chains.append(
        "[10:v]scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x071e2d,"
        "fps=30,tpad=stop_mode=clone:stop_duration=17.12,trim=duration=60[v4]"
    )
    for source in range(11, 15):
        out = source - 6
        chains.append(
            f"[{source}:v]scale=2050:1154:force_original_aspect_ratio=increase,crop=1920:1080,"
            f"zoompan=z='min(zoom+0.00040,1.11)':d=450:s=1920x1080:fps=30[v{out}]"
        )
    chains.append("".join(f"[v{i}]" for i in range(9)) + "concat=n=9:v=1:a=0[v]")
    command.extend([
        "-filter_complex", ";".join(chains), "-map", "[v]", "-map", "[a]", "-t", "180",
        "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(FINAL),
    ])
    run(command)
    run([ffmpeg, "-v", "error", "-i", str(FINAL), "-f", "null", "-"])
    print(FINAL)


if __name__ == "__main__":
    main()
