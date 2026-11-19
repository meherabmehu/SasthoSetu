"""Final AIBC cut: distinct scenarios plus an actual interactive browser demo."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "aibc-video"
ASSET = ROOT / "frontend" / "assets" / "images" / "aibc-video"
SCREEN = OUT / "screens"
LIVE = OUT / "live-demo-recording" / "page@b3e340762d7767a04d20d769b4255260.webm"
AUDIO = OUT / "narration-v2-neural.mp3"
VIDEO = OUT / "SasthoSetu_AIBC_2026_180s_final.mp4"


def ffmpeg() -> str:
    root = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Packages"
    found = list(root.glob("Gyan.FFmpeg.Essentials_*/**/bin/ffmpeg.exe"))
    if not found:
        raise FileNotFoundError("FFmpeg Essentials not found")
    return str(found[0])


def main() -> None:
    stills = [
        ASSET / "rural-problem-v1.png",          # 0:00–0:15 problem: urgent uncertainty
        ASSET / "rural-problem-flood-v1.png",    # 0:15–0:30 problem: travel delay
        ASSET / "rural-solution-v1.png",         # 0:30–0:45 solution: family support
        ASSET / "rural-solution-bangla-v1.png",  # 0:45–1:00 solution: Bangla-first use
        SCREEN / "08-ai-system-flow.png",        # 2:00–2:15 AI flow
        SCREEN / "06-presenter-ai.png",          # 2:15–2:30 AI safeguards
        ASSET / "rural-future-v1.png",           # 2:30–2:45 future scenario
        SCREEN / "07-presenter-impact.png",      # 2:45–3:00 future KPI / close
    ]
    missing = [str(path) for path in [*stills, LIVE, AUDIO] if not path.exists()]
    if missing:
        raise FileNotFoundError("Missing required production asset(s): " + ", ".join(missing))

    command = [ffmpeg(), "-y"]
    for still in stills[:4]:
        command.extend(["-i", str(still)])
    command.extend(["-i", str(LIVE)])
    for still in stills[4:]:
        command.extend(["-i", str(still)])
    command.extend(["-i", str(AUDIO)])

    # Four scenario stills, an actual 11-second browser recording slowed to
    # 60 seconds, then four distinct AI/future visuals. One still yields one
    # zoompan sequence; inputs are deliberately not looped.
    chains = []
    for index in range(4):
        chains.append(
            f"[{index}:v]scale=2050:1154:force_original_aspect_ratio=increase,"
            f"crop=1920:1080,zoompan=z='min(zoom+0.00040,1.11)':d=450:s=1920x1080:fps=30,"
            f"fade=t=in:st=0:d=0.5,fade=t=out:st=14.5:d=0.5[v{index}]"
        )
    chains.append(
        "[4:v]setpts=5.376344*PTS,scale=1920:1080:force_original_aspect_ratio=decrease,"
        "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x071e2d,fps=30,trim=duration=60,"
        "fade=t=in:st=0:d=0.5,fade=t=out:st=59.5:d=0.5[v4]"
    )
    for input_index in range(5, 9):
        output_index = input_index
        chains.append(
            f"[{input_index}:v]scale=2050:1154:force_original_aspect_ratio=increase,"
            f"crop=1920:1080,zoompan=z='min(zoom+0.00040,1.11)':d=450:s=1920x1080:fps=30,"
            f"fade=t=in:st=0:d=0.5,fade=t=out:st=14.5:d=0.5[v{output_index}]"
        )
    filters = ";".join(chains) + ";" + "".join(f"[v{i}]" for i in range(9)) + "concat=n=9:v=1:a=0[v]"
    command.extend([
        "-filter_complex", filters, "-map", "[v]", "-map", "9:a", "-af", "apad", "-t", "180",
        "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(VIDEO),
    ])
    subprocess.run(command, cwd=ROOT, check=True)
    subprocess.run([ffmpeg(), "-v", "error", "-i", str(VIDEO), "-f", "null", "-"], cwd=ROOT, check=True)
    print(VIDEO)


if __name__ == "__main__":
    main()
