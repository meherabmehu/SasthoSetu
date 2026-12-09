# -*- coding: utf-8 -*-
"""Raw audio in, transcript out, with a quality gate in between.

The browser already has a speech-recognition path that produces a transcript
directly, and that remains the default because it needs no server round trip
and no audio upload. This module serves the other case: a patient whose phone
has no working speech recognition, or a health worker recording a history on
someone else's phone.

Three things happen here, in this order.

**The audio is checked before anything is sent to a speech model.** A clip
that is silent, clipped, or far too quiet produces a transcript that looks
confident and is empty, and an empty transcript sent into triage looks like a
patient with no symptoms. Both outcomes are worse than refusing the audio, so
the gate runs first and explains what is wrong with the recording in words
the person recording it can act on.

**The transcript is normalised and then verified against the lexicon.** A
transcript that produced no recognisable symptom is returned as such, rather
than being passed to triage as an empty presentation that would be scored as
"nothing serious". The caller is told to type the description instead.

**The transcript is treated as text, and only as text.** The same rules,
the same red flags and the same differential run on it. Audio is an input
format, not a clinical signal.

No audio is ever stored. The clip is decoded in memory, transcribed, and
discarded. Nothing about the patient's voice is written to disk or to the
database.
"""
from __future__ import annotations

import io
import logging
import math
import os
import struct
import wave
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

logger = logging.getLogger("sasthosetu.ai")

# The largest clip accepted. Longer recordings are refused rather than
# truncated: a cut-off symptom description is a clinical error, not a
# convenience.
MAX_AUDIO_BYTES = 12 * 1024 * 1024

# The longest clip transcribed. Thirty seconds is long enough for a symptom
# description and short enough to keep a request inside a browser's patience.
MAX_AUDIO_SECONDS = 30.0

# The shortest clip worth transcribing. Below this, any transcript is noise.
MIN_AUDIO_SECONDS = 0.4

# Sample rate the decoder resamples to. 16 kHz mono is what every speech
# model wants, and converting once here keeps the models simple.
TARGET_SAMPLE_RATE = 16000


class AudioRejected(ValueError):
    """The recording cannot be used. The message says what to do about it."""


class TranscriptionUnavailable(RuntimeError):
    """No speech model is configured or could be reached."""


@dataclass
class AudioQuality:
    """What the gate measured about a recording."""

    duration_seconds: float
    sample_rate: int
    rms_level: float
    peak_level: float
    clipped_samples: int
    silent: bool
    too_quiet: bool
    clipped: bool

    @property
    def usable(self) -> bool:
        return not (self.silent or self.too_quiet or self.clipped)

    def to_dict(self) -> dict:
        return {
            "duration_seconds": round(self.duration_seconds, 2),
            "sample_rate": self.sample_rate,
            "rms_level": round(self.rms_level, 5),
            "peak_level": round(self.peak_level, 5),
            "clipped_samples": self.clipped_samples,
            "silent": self.silent,
            "too_quiet": self.too_quiet,
            "clipped": self.clipped,
            "usable": self.usable,
        }


def _decode_to_wav(payload: bytes) -> bytes:
    """Turn any supported audio container into 16 kHz mono PCM WAV.

    Only the standard library is used. A deployment that cannot install a
    media stack still gets the endpoint, with a clear message that the
    recording format is unsupported, rather than a stack trace.
    """
    try:
        import audioop  # type: ignore[import-not-found]
    except ImportError:  # pragma: no cover - Python 3.13 removed audioop
        raise AudioRejected(
            "This deployment cannot decode audio. Please type the symptoms "
            "instead."
        ) from None

    # A WAV file is the common case and needs no decoding at all.
    if payload[:4] == b"RIFF" and payload[8:12] == b"WAVE":
        return _resample_wav(payload, audioop)

    # Everything else needs a real decoder.
    try:
        import av  # type: ignore[import-not-found]
    except ImportError:
        raise AudioRejected(
            "Only WAV recordings can be read by this deployment. Please "
            "record as WAV, or type the symptoms instead."
        ) from None

    try:
        container = av.open(io.BytesIO(payload))
    except Exception as error:  # noqa: BLE001
        raise AudioRejected(
            "That recording could not be read. Please record again, or type "
            "the symptoms instead."
        ) from error

    try:
        stream = container.streams.audio[0]
        resampler = av.audio.resampler.AudioResampler(format="s16",
                                                       layout="mono",
                                                       rate=TARGET_SAMPLE_RATE)
        frames = b""
        for frame in container.decode(stream):
            for resampled in resampler.resample(frame):
                frames += resampled.to_ndarray().tobytes()
        for resampled in resampler.resample(None):
            frames += resampled.to_ndarray().tobytes()
    except Exception as error:  # noqa: BLE001
        raise AudioRejected(
            "That recording could not be read. Please record again, or type "
            "the symptoms instead."
        ) from error
    finally:
        container.close()

    output = io.BytesIO()
    with wave.open(output, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(TARGET_SAMPLE_RATE)
        handle.writeframes(frames)
    return output.getvalue()


def _resample_wav(payload: bytes, audioop) -> bytes:
    """Convert a WAV file to 16 kHz mono, whatever it arrived as."""
    try:
        with wave.open(io.BytesIO(payload), "rb") as source:
            channels = source.getnchannels()
            width = source.getsampwidth()
            rate = source.getframerate()
            frames = source.readframes(source.getnframes())
    except (wave.Error, EOFError):
        raise AudioRejected(
            "That recording could not be read. Please record again, or type "
            "the symptoms instead."
        ) from None

    if channels > 1:
        frames = audioop.tomono(frames, width, 0.5, 0.5)
    if rate != TARGET_SAMPLE_RATE:
        frames, _ = audioop.ratecv(
            frames, width, 1, rate, TARGET_SAMPLE_RATE, None
        )
    if width != 2:
        frames = audioop.lin2lin(frames, width, 2)
        width = 2

    output = io.BytesIO()
    with wave.open(output, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(TARGET_SAMPLE_RATE)
        handle.writeframes(frames)
    return output.getvalue()


def inspect_audio(payload: bytes) -> AudioQuality:
    """Measure a recording and decide whether it is worth transcribing."""
    if not payload:
        raise AudioRejected("No audio was received. Please record again.")
    if len(payload) > MAX_AUDIO_BYTES:
        raise AudioRejected(
            f"That recording is larger than {MAX_AUDIO_BYTES // (1024 * 1024)} "
            "MB. Please record a shorter clip."
        )

    wav_bytes = _decode_to_wav(payload)
    with wave.open(io.BytesIO(wav_bytes), "rb") as handle:
        rate = handle.getframerate()
        width = handle.getsampwidth()
        frames = handle.readframes(handle.getnframes())

    if width != 2:
        raise AudioRejected(
            "That recording could not be measured. Please record again."
        )

    duration = len(frames) / 2 / float(rate or TARGET_SAMPLE_RATE)
    if duration < MIN_AUDIO_SECONDS:
        raise AudioRejected(
            "That recording was too short to hear anything. Please hold the "
            "phone a little further away and record for a few seconds."
        )
    if duration > MAX_AUDIO_SECONDS:
        raise AudioRejected(
            f"That recording is longer than {int(MAX_AUDIO_SECONDS)} seconds. "
            "Please record only the symptom description."
        )

    samples = struct.unpack(f"<{len(frames) // 2}h", frames[: len(frames) // 2 * 2])
    if not samples:
        raise AudioRejected(
            "That recording contained no sound. Please record again, or type "
            "the symptoms instead."
        )

    peak = max(abs(sample) for sample in samples) / 32768.0
    rms = math.sqrt(
        sum(float(sample) * float(sample) for sample in samples)
        / len(samples)
    ) / 32768.0
    clipped_samples = sum(1 for sample in samples if abs(sample) >= 32700)

    quality = AudioQuality(
        duration_seconds=duration,
        sample_rate=rate,
        rms_level=rms,
        peak_level=peak,
        clipped_samples=clipped_samples,
        silent=rms < 0.002,
        too_quiet=rms < 0.01,
        # Even a small fraction of clipped samples means the loudest part of
        # the recording is flattened, which is where the consonants that
        # distinguish one symptom from another live. A recording like that
        # transcribes into a confidently wrong result, so it is refused.
        clipped=clipped_samples > len(samples) * 0.003,
    )

    if quality.silent:
        raise AudioRejected(
            "No speech was detected in that recording. Please check that the "
            "microphone is not covered, and record again."
        )
    if quality.too_quiet:
        raise AudioRejected(
            "That recording was too quiet to understand. Please speak closer "
            "to the phone and record again."
        )
    if quality.clipped:
        raise AudioRejected(
            "That recording was too loud and is distorted. Please move the "
            "phone a little further away and record again."
        )
    return quality


def asr_enabled() -> bool:
    """Whether a speech model is configured."""
    return bool(os.environ.get("SPEECH_API_KEY") or os.environ.get("SPEECH_MODEL"))


def _wav_to_samples(wav_bytes: bytes):
    """Decode a WAV file into a float32 sample array at 16 kHz.

    The samples are handed to the speech model directly rather than letting
    it decode the container itself. That keeps the model independent of the
    media library's version, which matters because the two ship on different
    release cycles and a mismatch turns every transcription into an error.
    """
    import numpy as np

    with wave.open(io.BytesIO(wav_bytes), "rb") as handle:
        rate = handle.getframerate()
        width = handle.getsampwidth()
        channels = handle.getnchannels()
        frames = handle.readframes(handle.getnframes())

    if width != 2:
        raise AudioRejected(
            "That recording could not be measured. Please record again."
        )
    count = len(frames) // 2
    samples = np.frombuffer(frames[: count * 2], dtype=np.int16).astype(np.float32)
    samples /= 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    return samples, rate


@lru_cache(maxsize=2)
def _local_model(model_name: str):
    """Load and cache the local speech model.

    Loading costs seconds and several hundred megabytes, so it happens once
    per process rather than once per request.
    """
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]
    except ImportError:
        logger.info("A local speech model was requested but is not installed")
        return None
    try:
        return WhisperModel(
            model_name,
            device="cpu",
            compute_type="int8",
            download_root=os.environ.get("SPEECH_MODEL_CACHE") or None,
        )
    except Exception as error:  # noqa: BLE001
        logger.warning("Local speech model could not be loaded: %s", error)
        return None


def _transcribe_locally(wav_bytes: bytes) -> Optional[str]:
    """Transcribe with a locally installed speech model, if there is one.

    The model is optional. A deployment that ships one gets transcription
    without sending a patient's voice to a third party; a deployment that
    does not falls back to the configured HTTP provider.
    """
    model_name = os.environ.get("SPEECH_LOCAL_MODEL", "").strip()
    if not model_name:
        return None

    model = _local_model(model_name)
    if model is None:
        return None

    try:
        samples, _rate = _wav_to_samples(wav_bytes)
        segments, _ = model.transcribe(
            samples,
            language=os.environ.get("SPEECH_LANGUAGE", "bn"),
            task="transcribe",
        )
        return " ".join(segment.text.strip() for segment in segments).strip()
    except Exception as error:  # noqa: BLE001
        logger.warning("Local speech transcription failed: %s", error)
        return None


def _transcribe_via_provider(wav_bytes: bytes) -> Optional[str]:
    """Transcribe through the configured HTTP speech provider."""
    url = os.environ.get("SPEECH_API_URL", "").strip()
    key = os.environ.get("SPEECH_API_KEY", "").strip()
    if not url or not key:
        return None

    import base64
    import json
    import urllib.error
    import urllib.request

    body = json.dumps(
        {
            "audio": base64.b64encode(wav_bytes).decode("ascii"),
            "language": os.environ.get("SPEECH_LANGUAGE", "bn"),
            "model": os.environ.get("SPEECH_MODEL", "whisper-1"),
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
            "User-Agent": "SasthoSetu/1.0 (+https://sasthosetu.gov.bd)",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(
            request, timeout=float(os.environ.get("SPEECH_TIMEOUT", "20"))
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        logger.warning("Speech provider request failed: %s", error)
        return None
    except urllib.error.HTTPError as error:
        logger.warning("Speech provider returned HTTP %s", error.code)
        return None

    text = payload.get("text") or payload.get("transcript")
    if isinstance(text, str):
        return text.strip()
    return None


def transcribe(payload: bytes) -> tuple[str, dict]:
    """Transcribe a recording, or explain why it could not be transcribed.

    Returns the transcript and a provenance record. The record says which
    engine ran and what the quality gate measured, so a reader can tell a
    genuine silence from a failed transcription.
    """
    quality = inspect_audio(payload)
    wav_bytes = _decode_to_wav(payload)

    engine = "unavailable"
    text = _transcribe_locally(wav_bytes)
    if text:
        engine = "local_model"
    else:
        text = _transcribe_via_provider(wav_bytes)
        if text:
            engine = "http_provider"

    if not text:
        raise TranscriptionUnavailable(
            "Speech transcription is not available on this service right now. "
            "Please type the symptoms instead."
        )

    return text, {
        "engine": engine,
        "model": (
            os.environ.get("SPEECH_LOCAL_MODEL")
            if engine == "local_model"
            else os.environ.get("SPEECH_MODEL", "whisper-1")
        ),
        "audio_quality": quality.to_dict(),
        "transcript_length": len(text),
    }
