# -*- coding: utf-8 -*-
"""The audio path must refuse a bad recording before it produces a transcript.

A speech model given silence, a clipped clip or a 0.2 second fragment will
still return text, and that text is confidently empty. An empty transcript
entering triage is scored as "nothing serious", which is the worst possible
outcome for a patient who recorded their symptoms. These tests pin the gate
that prevents it.

The tests build their audio in memory, so they need no fixtures and no
network. The transcription engine itself is not exercised: it is optional and
deployment-specific. What is tested is everything around it, which is the
part that must behave identically everywhere.
"""
import io
import math
import os
import struct
import unittest
import wave

from app.ai.voice import (
    MAX_AUDIO_SECONDS,
    AudioRejected,
    AudioQuality,
    TranscriptionUnavailable,
    asr_enabled,
    inspect_audio,
)


def build_wav(
    *,
    seconds: float = 1.0,
    rate: int = 16000,
    amplitude: float = 0.3,
    channels: int = 1,
    clipped_fraction: float = 0.0,
) -> bytes:
    """A WAV file in memory.

    ``amplitude`` is the fraction of full scale the tone reaches, so a quiet
    clip and a loud clip are one number apart. ``clipped_fraction`` is the
    share of samples driven to the ceiling, which is what a phone held too
    close actually records.
    """
    frames = bytearray()
    total = int(seconds * rate)
    every = int(1 / clipped_fraction) if clipped_fraction else 0
    for index in range(total):
        value = math.sin(2 * math.pi * 220 * index / rate)
        sample = int(value * amplitude * 32767)
        if every and index % every == 0:
            sample = 32767
        for _ in range(channels):
            frames += struct.pack("<h", max(-32768, min(32767, sample)))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(bytes(frames))
    return buffer.getvalue()


class AudioQualityGateTests(unittest.TestCase):
    def test_a_normal_recording_is_accepted_and_measured(self):
        quality = inspect_audio(build_wav(seconds=1.0, amplitude=0.3))
        self.assertTrue(quality.usable)
        self.assertAlmostEqual(1.0, quality.duration_seconds, places=1)
        self.assertEqual(16000, quality.sample_rate)
        self.assertFalse(quality.silent)
        self.assertFalse(quality.too_quiet)
        self.assertFalse(quality.clipped)

    def test_silence_is_refused_rather_than_transcribed(self):
        """An empty transcript would be scored as a patient with no symptoms."""
        with self.assertRaises(AudioRejected) as caught:
            inspect_audio(build_wav(seconds=1.0, amplitude=0.0))
        self.assertIn("No speech was detected", str(caught.exception))

    def test_a_recording_too_quiet_to_understand_is_refused(self):
        with self.assertRaises(AudioRejected) as caught:
            inspect_audio(build_wav(seconds=1.0, amplitude=0.005))
        self.assertIn("too quiet", str(caught.exception))

    def test_a_clipped_recording_is_refused(self):
        """Clipping flattens the consonants that distinguish one symptom from
        another, so it transcribes into a confidently wrong result."""
        with self.assertRaises(AudioRejected) as caught:
            inspect_audio(
                build_wav(seconds=1.0, amplitude=0.6, clipped_fraction=0.05)
            )
        self.assertIn("too loud", str(caught.exception))

    def test_a_recording_too_short_to_carry_a_symptom_is_refused(self):
        with self.assertRaises(AudioRejected) as caught:
            inspect_audio(build_wav(seconds=0.1, amplitude=0.3))
        self.assertIn("too short", str(caught.exception))

    def test_a_recording_longer_than_the_budget_is_refused_not_truncated(self):
        """A cut-off symptom description is a clinical error."""
        with self.assertRaises(AudioRejected) as caught:
            inspect_audio(build_wav(seconds=MAX_AUDIO_SECONDS + 1, amplitude=0.3))
        self.assertIn("longer than", str(caught.exception))

    def test_no_audio_at_all_is_refused(self):
        with self.assertRaises(AudioRejected):
            inspect_audio(b"")

    def test_a_stereo_recording_is_accepted(self):
        """Phones record in stereo more often than not, and the patient's
        voice sits on one channel."""
        quality = inspect_audio(build_wav(seconds=1.0, amplitude=0.3, channels=2))
        self.assertTrue(quality.usable)

    def test_a_different_sample_rate_is_resampled_rather_than_refused(self):
        quality = inspect_audio(build_wav(seconds=1.0, rate=8000, amplitude=0.3))
        self.assertEqual(16000, quality.sample_rate)
        self.assertTrue(quality.usable)

    def test_the_quality_record_can_be_serialised_for_an_audit_trail(self):
        record = inspect_audio(build_wav(seconds=1.0)).to_dict()
        self.assertTrue(record["usable"])
        self.assertIn("rms_level", record)
        self.assertIn("clipped_samples", record)


class TranscriptionUnavailableTests(unittest.TestCase):
    def test_transcription_unavailable_is_a_distinct_error(self):
        """The endpoint answers 422 for a bad recording and 503 for a missing
        speech engine. Conflating them would tell a patient their speech was
        unintelligible when the service was simply not configured."""
        self.assertTrue(issubclass(TranscriptionUnavailable, RuntimeError))
        self.assertFalse(issubclass(TranscriptionUnavailable, AudioRejected))


class AudioQualityRecordTests(unittest.TestCase):
    def test_an_unusable_recording_reports_why(self):
        quality = AudioQuality(
            duration_seconds=1.0,
            sample_rate=16000,
            rms_level=0.0005,
            peak_level=0.001,
            clipped_samples=0,
            silent=True,
            too_quiet=True,
            clipped=False,
        )
        self.assertFalse(quality.usable)
        self.assertTrue(quality.to_dict()["silent"])


class SpeechConfigurationTests(unittest.TestCase):
    def test_groq_sends_audio_as_a_multipart_file(self):
        from unittest.mock import patch

        from app.ai.voice import _transcribe_via_provider

        with (
            patch.dict(os.environ, {
                "SPEECH_API_URL": "https://api.groq.com/openai/v1/audio/transcriptions",
                "SPEECH_API_KEY": "fixture-token",
                "SPEECH_MODEL": "whisper-large-v3",
            }),
            patch("httpx2.post") as post,
        ):
            post.return_value.json.return_value = {"text": "fever"}
            self.assertEqual("fever", _transcribe_via_provider(b"wave fixture", "bn"))
            options = post.call_args.kwargs
        self.assertEqual({"model": "whisper-large-v3", "language": "bn"}, options["data"])
        self.assertEqual(("recording.wav", b"wave fixture", "audio/wav"), options["files"]["file"])
        self.assertFalse(options["follow_redirects"])

    def test_speech_is_off_until_a_provider_is_configured(self):
        previous = {
            key: os.environ.pop(key, None)
            for key in ("SPEECH_API_KEY", "SPEECH_API_URL", "SPEECH_MODEL", "SPEECH_LOCAL_MODEL")
        }
        try:
            self.assertFalse(asr_enabled())
            os.environ["SPEECH_MODEL"] = "whisper-1"
            self.assertFalse(asr_enabled())
            os.environ["SPEECH_LOCAL_MODEL"] = "small"
            self.assertTrue(asr_enabled())
            os.environ.pop("SPEECH_LOCAL_MODEL")
            os.environ["SPEECH_API_KEY"] = "fixture-token"
            self.assertFalse(asr_enabled())
            os.environ["SPEECH_API_URL"] = "https://example.test/transcribe"
            self.assertTrue(asr_enabled())
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


class MicrophonePermissionTests(unittest.TestCase):
    """The pages must be allowed to use the microphone the voice button asks for.

    The voice button records through the browser. A Permissions-Policy of
    microphone=() blocks that on every page the application serves, so voice
    input fails for every user while every server-side test still passes.
    """

    @staticmethod
    def _microphone(policy: str) -> str:
        directives = dict(
            part.strip().split("=", 1) for part in policy.split(",") if part.strip()
        )
        return directives.get("microphone", "")

    def test_pages_served_by_the_api_allow_the_microphone_for_this_origin(self):
        from app.core.middleware import SECURITY_HEADERS

        self.assertEqual("(self)", self._microphone(SECURITY_HEADERS["Permissions-Policy"]))

    def test_the_static_deployment_allows_the_microphone_for_this_origin(self):
        import json
        from pathlib import Path

        manifest = Path(__file__).resolve().parents[2] / "vercel.json"
        rules = json.loads(manifest.read_text(encoding="utf-8"))["headers"]
        policies = [
            header["value"] for rule in rules for header in rule["headers"]
            if header["key"] == "Permissions-Policy"
        ]
        self.assertTrue(policies)
        for policy in policies:
            self.assertEqual("(self)", self._microphone(policy))


if __name__ == "__main__":
    unittest.main()
