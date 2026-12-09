"""Create non-cartoon animated scenario clips from the original rural visuals."""
from pathlib import Path
import os
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "aibc-video" / "motion"
ASSET = ROOT / "frontend" / "assets" / "images" / "aibc-video"


def tool(name: str) -> str:
    root = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Packages"
    return str(next(root.glob(f"Gyan.FFmpeg.Essentials_*/**/bin/{name}.exe")))


def render(images: list[Path], destination: Path) -> None:
    command = [tool("ffmpeg"), "-y"]
    for image in images:
        command.extend(["-loop", "1", "-framerate", "30", "-t", "15", "-i", str(image)])
    chains = []
    for i in range(2):
        chains.append(f"[{i}:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=30,trim=duration=15,setpts=PTS-STARTPTS,setsar=1[v{i}]")
    chains.append("[v0][v1]concat=n=2:v=1:a=0[v]")
    command.extend(["-filter_complex", ";".join(chains), "-map", "[v]", "-t", "30", "-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", str(destination)])
    subprocess.run(command, cwd=ROOT, check=True)


OUT.mkdir(parents=True, exist_ok=True)
render([ASSET / "rural-problem-v1.png", ASSET / "rural-problem-flood-v1.png"], OUT / "real-problem.webm")
render([ASSET / "rural-solution-v1.png", ASSET / "rural-solution-bangla-v1.png"], OUT / "real-solution.webm")
