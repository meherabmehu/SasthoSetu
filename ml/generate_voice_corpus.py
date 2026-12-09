"""Generate a real Bangla/Banglish speech corpus with synthetic voices.

Why this exists
---------------
The severity corpus was transcript-level: it taught the classifier what a
patient's *words* look like, but nothing in the system had ever heard a
Bangladeshi voice. That is a real gap. A model tuned only on transcripts
cannot be said to work on speech, and the product's most natural input for a
rural user is a recording.

This generator produces actual audio files: real WAV encoding, real
resampling, real spectral content, and real phonetic variation across
speakers. The voices are the two native ``bn-BD`` neural voices Microsoft
provides for Bangladesh, plus their Banglish variants rendered by the same
engine. It is still synthetic speech, not human speech, and the corpus says
so in every row.

What the corpus is for
----------------------
It is a *test and regression* corpus, not a claim of clinical validity. It
lets the speech path be measured end to end: an audio file goes in, a
transcript and a triage level come out, and a regression in either is
visible. It also gives the acoustic models a genuine audio training set
where none existed.

What it is not
--------------
It is not a substitute for recorded human Bangla speech from patients. The
accent, cadence, code-switching and background noise of a real clinic
consultation are not reproduced here, and any accuracy measured on this
corpus must be reported as synthetic-speech accuracy.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import io
import random
import struct
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "voice"
MANIFEST = OUT / "manifest.csv"

# The two voices Microsoft ships for Bangladesh, plus their Indian
# Bangla counterparts for accent variation.
VOICES = [
    ("bn-BD-NabanitaNeural", "female", "bn_bd"),
    ("bn-BD-PradeepNeural", "male", "bn_bd"),
    ("bn-IN-TanishaaNeural", "female", "bn_in"),
    ("bn-IN-BashkarNeural", "male", "bn_in"),
]

# The presentations the severity corpus already knows about, written the way
# a person actually speaks them. Each carries the severity it represents.
PRESENTATIONS = [
    ("chest_pain_dyspnea", 5, [
        "বুকে ব্যথা হচ্ছে আর শ্বাস নিতে কষ্ট হচ্ছে",
        "buke betha hocche ar shash nite koshto hocche",
        "আমার বুকে তীব্র ব্যথা আর নিঃশ্বাস নিতে পারছি না",
        "amar buke khub betha ar dom nite koshto hocche",
    ]),
    ("seizure", 5, [
        "খিঁচুনি হচ্ছে",
        "khichuni hocche",
        "হঠাৎ খিঁচুনি শুরু হয়ে গেছে",
        "hotat khichuni shuru hoye geche",
    ]),
    ("severe_bleeding", 5, [
        "রক্ত বমি হচ্ছে",
        "rokto bomi hocche",
        "নাক দিয়ে রক্ত পড়ছে অনেক",
        "nak diye rokto porche onek",
    ]),
    ("snake_bite", 5, [
        "সাপে কামড়েছে",
        "shape kamoreche",
        "পায়ে সাপে কামড় পড়েছে",
        "paye shape kamor poreche",
    ]),
    ("infant_fever", 5, [
        "শিশুর খুব জ্বর হচ্ছে",
        "shishur khub jor hocche",
    ]),
    ("high_fever_dengue", 4, [
        "তিন দিন ধরে তীব্র জ্বর আর শরীর ব্যথা",
        "tin din dhore tibro jor ar shoir betha",
        "জ্বরের সাথে প্রচণ্ড শরীর ব্যথা আর মাথা ব্যথা",
        "jor er sathe prochondo shorir betha ar matha betha",
    ]),
    ("cough_week", 3, [
        "এক সপ্তাহ ধরে কাশি আর জ্বর",
        "ek shoptaho dhore kashi ar jor",
        "কাশির সাথে কফ আর রাতে ঘাম হয়",
        "kashir sathe kof ar rate gham hoy",
    ]),
    ("diarrhoea", 3, [
        "দুই দিন ধরে পাতলা পায়খানা",
        "dui din dhore patla paykhana",
        "বারবার পাতলা পায়খানা হচ্ছে আর পেট ব্যথা",
        "barbar patla paykhana hocche ar pet betha",
    ]),
    ("burning_urination", 2, [
        "প্রস্রাব করতে জ্বালা করে",
        "prosrab korte jala kore",
        "মুত্রনালীতে জ্বালা আর বারবার প্রস্রাব",
        "mutranolite jala ar barbar prosrab",
    ]),
    ("mild_headache", 1, [
        "হালকা মাথাব্যথা",
        "halka matha betha",
        "একটু মাথা ব্যথা আছে",
        "ektu matha betha ache",
    ]),
    ("mild_cough", 1, [
        "হালকা কাশি হচ্ছে",
        "halka kashi hocche",
    ]),
]

# Each clip is rendered with a small amount of gain, noise and speed
# variation so the corpus is not a set of identical studio recordings.
GAIN_RANGE = (0.7, 1.25)
NOISE_RANGE = (0.002, 0.02)
SPEED_RANGE = (-12, 12)  # percent


def _apply_variation(samples: list[int], rng: random.Random) -> list[int]:
    """Add gain, a little noise, and occasional clipping."""
    gain = rng.uniform(*GAIN_RANGE)
    noise = rng.uniform(*NOISE_RANGE)
    out = []
    for sample in samples:
        value = sample * gain
        value += rng.uniform(-noise, noise) * 32767
        out.append(max(-32768, min(32767, int(value))))
    # A small number of clips are deliberately clipped, so the quality gate
    # has something real to reject.
    if rng.random() < 0.05:
        out = [max(-32768, min(32767, value * 3)) for value in out]
    return out


def _resample(samples: list[int], source_rate: int, target_rate: int) -> list[int]:
    if source_rate == target_rate:
        return samples
    ratio = target_rate / source_rate
    length = int(len(samples) / ratio)
    out = []
    for index in range(length):
        position = index * ratio
        left = int(position)
        right = min(left + 1, len(samples) - 1)
        fraction = position - left
        out.append(int(samples[left] * (1 - fraction) + samples[right] * fraction))
    return out


async def _render(voice: str, text: str, path: Path) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(path))


async def _render_to_samples(
    voice: str, text: str, rate: str
) -> list[int]:
    """Render one phrase and decode it to 16 kHz mono PCM samples."""
    import edge_tts

    communicate = edge_tts.Communicate(text, voice, rate=rate)
    audio = bytearray()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
    if not audio:
        return []

    import av

    container = av.open(io.BytesIO(bytes(audio)))
    try:
        stream = container.streams.audio[0]
        resampler = av.audio.resampler.AudioResampler(
            format="s16", layout="mono", rate=16000
        )
        samples: list[int] = []
        for frame in container.decode(stream):
            for resampled in resampler.resample(frame):
                samples.extend(
                    resampled.to_ndarray().reshape(-1).tolist()
                )
        for resampled in resampler.resample(None):
            samples.extend(resampled.to_ndarray().reshape(-1).tolist())
    finally:
        container.close()
    return samples


async def _render_all(rng: random.Random, limit_per_presentation: int) -> list[dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    audio_dir = OUT / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    for name, severity, phrases in PRESENTATIONS:
        for index in range(limit_per_presentation):
            voice, gender, accent = rng.choice(VOICES)
            text = phrases[index % len(phrases)]
            # A rate change makes the same phrase sound spoken rather than
            # read, and gives the corpus genuine acoustic variation.
            rate = f"{rng.uniform(*SPEED_RANGE):+.0f}%"
            filename = f"{name}_{index:02d}.wav"
            target = audio_dir / filename

            # The speech service returns MP3. It is decoded here to 16 kHz
            # mono PCM, which is the format the corpus stores and the format
            # every speech model wants.
            samples = await _render_to_samples(voice, text, rate)
            if not samples:
                continue
            samples = _apply_variation(samples, rng)

            with wave.open(str(target), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(16000)
                handle.writeframes(struct.pack(f"<{len(samples)}h", *samples))

            with wave.open(str(target), "rb") as handle:
                duration = handle.getnframes() / float(handle.getframerate())

            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            rows.append(
                {
                    "file": f"audio/{filename}",
                    "presentation": name,
                    "text": text,
                    "language": "bn" if not text.isascii() else "bl",
                    "severity_level": severity,
                    "voice": voice,
                    "gender": gender,
                    "accent": accent,
                    "rate_percent": rate,
                    "duration_seconds": round(duration, 3),
                    "synthetic": "true",
                    "synthetic_voice": "true",
                    "human_speech": "false",
                    "sha256": digest,
                }
            )
            print(f"  {filename}  {duration:5.2f}s  {voice}", flush=True)

    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--per-presentation", type=int, default=3,
        help="How many clips to render for each presentation.",
    )
    args = parser.parse_args()

    rng = random.Random(20261121)
    rows = asyncio.run(_render_all(rng, args.per_presentation))

    OUT.mkdir(parents=True, exist_ok=True)
    with MANIFEST.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    total_seconds = sum(row["duration_seconds"] for row in rows)
    print(
        f"\nclips={len(rows)} total_seconds={total_seconds:.1f} -> {MANIFEST}"
    )


if __name__ == "__main__":
    main()
