"""Rulebook-cut video: six synchronised chapters, no timer or slow motion."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "aibc-video"
ASSET = ROOT / "frontend" / "assets" / "images" / "aibc-video"
SCREEN = OUT / "screens"
LIVE_DIR = OUT / "live-demo-recording"
FINAL = Path(os.environ.get("AIBC_FINAL_VIDEO", OUT / "SasthoSetu_AIBC_2026_180s_sync.mp4"))
TEMP_FINAL = FINAL.with_name(FINAL.stem + ".rendering.mp4")

SECTIONS = [
    "In Bangladesh, a family can face chest pain, fever, or breathing difficulty far from care. Flooded travel routes, low bandwidth and language barriers make the first decision difficult. Our users are patients and families, especially outside urban centres. They do not need an autonomous diagnosis. They need a safe next step: self-care, clinician contact, or emergency help. A delayed first decision can turn uncertainty into risk.",
    "SasthoSetu is Bangla-first AI-assisted care navigation for that first moment. People can write or speak Bangla, Banglish or English. The system returns an explainable pathway while clinicians stay central. It is not a generic chatbot: deterministic safety rules can escalate an urgent case, and no LLM or ML score can downgrade that rule. The design is mobile-friendly, low-bandwidth aware, consent-based and privacy conscious.",
    "This is the real deployed demo. We type a Bangla symptom description and submit it. The system returns an urgent pathway with clear warning language, a reason and clinician-review references. This is decision support, not diagnosis. It is designed to direct a concerning case toward urgent care instead of false reassurance. What you see is the deployed product running normally, not a mock screen.",
    "From the live result we move through emergency hospital discovery and verified doctor matching. The wider platform also includes multilingual interfaces, consent-controlled records, signed prescriptions, provider readiness checks, operations monitoring and sandbox payment scaffolding. We do not claim that payment, SMS, IVR, bed capacity or every provider integration is live. Each remains clearly labelled until a validated partner connection is available.",
    "Our AI has five sequential layers. First, a user writes or speaks Bangla, Banglish, or English. Second, a constrained LLM removes identifying details and normalises symptoms. Third, the deterministic safety graph checks red flags and locks urgent escalation. Fourth, calibrated ML and WHO RAG add confidence and review references. Finally, the output explains the reason, sources, and verified-care handoff. No LLM or ML score can downgrade an emergency route.",
    "Next we will run a consented clinician usability pilot. We will measure pathway completion, clinician agreement, emergency false negatives and Bangla task success. Where complete local real-world data was unavailable, this prototype uses documented lawful online and reference data, not invented patient outcomes. Governed, consented local data will make evaluation and local contextual performance smoother and stronger. Our goal is appropriate care sooner, with privacy and clinical judgment central.",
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
        part = OUT / f"sync-narration-v6-{index}.mp3"
        if not part.exists() or part.stat().st_size == 0:
            run([str(ROOT / ".venv" / "Scripts" / "edge-tts.exe"), "--voice", "en-US-AvaMultilingualNeural", "--rate", "+0%", "--text", narration, "--write-media", str(part)])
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

    scenario_mode = os.environ.get("AIBC_SCENARIO_MODE", "cartoon")
    scenario_visuals = (
        [OUT / "motion" / "real-problem.webm", OUT / "motion" / "real-solution.webm"]
        if scenario_mode == "real" else
        [OUT / "motion" / "cartoon-problem-v5.webm", OUT / "motion" / "cartoon-solution-v5.webm"]
    )
    visuals = [
        *scenario_visuals,
        OUT / "motion" / "ai-native-stable.webm", OUT / "motion" / "future-impact.webm",
    ]
    nav_audit = LIVE_DIR / "nav-audit.png"
    handoff_end = LIVE_DIR / "latest-end.png"
    missing = [str(path) for path in [*visuals, live, nav_audit, handoff_end, *parts] if not path.exists()]
    if missing:
        raise FileNotFoundError("Missing asset(s): " + ", ".join(missing))
    command = [ffmpeg, "-y"]
    command.extend(audio_inputs)
    for scene in visuals[:2]:
        command.extend(["-i", str(scene)])
    command.extend(["-i", str(live), "-i", str(nav_audit), "-i", str(handoff_end)])
    for scene in visuals[2:]:
        command.extend(["-i", str(scene)])

    # Input 6 onward: two animated opening scenes, a normal-speed real demo, then
    # two separately captured live product states. The handoff has no freeze
    # frame, slow-motion, error screen, or presenter/timer page.
    chains = [audio_filters]
    for source, out in ((6, 0), (7, 1)):
        chains.append(
            f"[{source}:v]scale=1920:1080:force_original_aspect_ratio=decrease,"
            "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x071e2d,fps=30,"
            f"trim=duration=30,setpts=PTS-STARTPTS,settb=1/30,setsar=1[v{out}]"
        )
    chains.append(
        "[8:v]scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x071e2d,"
        "fps=30,trim=duration=41.56,setpts=PTS-STARTPTS,settb=1/30,setsar=1[v2]"
    )
    for source, out in ((9, 3), (10, 4)):
        chains.append(
            f"[{source}:v]scale=2050:1154:force_original_aspect_ratio=increase,crop=1920:1080,"
            "zoompan=z='min(zoom+0.00045,1.10)':d=277:s=1920x1080:fps=30,setsar=1"
            f"[v{out}]"
        )
    for source, out in ((11, 5), (12, 6)):
        chains.append(
            f"[{source}:v]scale=1920:1080:force_original_aspect_ratio=decrease,"
            "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x071e2d,fps=30,"
            f"trim=duration=30,setpts=PTS-STARTPTS,settb=1/30,setsar=1[v{out}]"
        )
    chains.append("".join(f"[v{i}]" for i in range(7)) + "concat=n=7:v=1:a=0[v]")
    command.extend([
        "-filter_complex", ";".join(chains), "-map", "[v]", "-map", "[a]", "-t", "180",
        "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(TEMP_FINAL),
    ])
    run(command)
    run([ffmpeg, "-v", "error", "-xerror", "-i", str(TEMP_FINAL), "-f", "null", "-"])
    TEMP_FINAL.replace(FINAL)
    print(FINAL)


if __name__ == "__main__":
    main()
