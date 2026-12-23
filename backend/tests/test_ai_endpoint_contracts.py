# -*- coding: utf-8 -*-
"""Each AI endpoint must keep the request contract its callers expect.

A route decorator is a one-line change with a wide blast radius: stacking a
second path onto a handler that declares an UploadFile makes that handler
answer every path with a file-upload error. The drug-check endpoint takes a
JSON body of drug names, and a voice endpoint takes an audio file, and the
two must not be confused.

These tests send each endpoint the payload it is documented to accept, and
require the response to be about that payload.
"""
import io
import os
import struct
import tempfile
import unittest
import uuid
import wave
from pathlib import Path
from unittest.mock import patch

_TMP = tempfile.mkdtemp()
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_TMP).as_posix()}/voice_routes.db"
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.base import Base  # noqa: E402

PASSWORD = "Passw0rd@123"


def silent_wav(seconds: float = 1.0, rate: int = 16000) -> bytes:
    """A silent WAV file, which the quality gate must refuse."""
    frames = struct.pack(
        f"<{int(seconds * rate)}h", *([0] * int(seconds * rate))
    )
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(frames)
    return buffer.getvalue()


class AiEndpointContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        cls.client = TestClient(app, raise_server_exceptions=False)

    def _account(self):
        email = f"routes-{uuid.uuid4().hex[:8]}@example.com"
        self.client.post(
            "/api/v1/users",
            json={
                "full_name": "Route Test",
                "email": email,
                "phone": f"017{uuid.uuid4().int % 100000000:08d}",
                "password": PASSWORD,
            },
        )
        login = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": PASSWORD},
        )
        token = login.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    def test_drug_check_accepts_a_json_body_of_drug_names(self):
        """It answers about the drugs it was given, not about an upload."""
        headers = self._account()
        response = self.client.post(
            "/api/v1/ai/drug-check",
            json={"drugs": ["paracetamol", "ibuprofen"]},
            headers=headers,
        )
        self.assertEqual(200, response.status_code)
        body = response.json()
        self.assertEqual(
            ["paracetamol", "ibuprofen"], body["normalized_drugs"]
        )
        self.assertIn("flagged_interactions", body)

    def test_oversize_photo_is_rejected_before_inference(self):
        headers = self._account()
        for kind in ("skin", "xray", "eye", "oral"):
            with self.subTest(kind=kind), patch(
                f"app.modules.ai.routes.MAX_{kind.upper()}_IMAGE_BYTES", 8
            ):
                response = self.client.post(
                    f"/api/v1/ai/{kind}-check",
                    files={"image": ("sample.png", b"fixture-payload", "image/png")},
                    headers=headers,
                )
                self.assertEqual(response.status_code, 413)

    def test_the_voice_endpoint_does_not_answer_the_drug_check_path(self):
        """The two endpoints take different payloads. A shared handler would
        answer the drug path with a request for an audio file."""
        headers = self._account()
        response = self.client.post(
            "/api/v1/ai/drug-check",
            json={"drugs": ["paracetamol"]},
            headers=headers,
        )
        self.assertNotIn("audio", response.text)

    def test_the_voice_endpoint_refuses_a_silent_recording(self):
        """Silence produces a confidently empty transcript, which triage
        would score as a patient with no symptoms."""
        headers = self._account()
        response = self.client.post(
            "/api/v1/ai/voice/transcribe",
            files={"audio": ("clip.wav", silent_wav(), "audio/wav")},
            headers=headers,
        )
        self.assertEqual(422, response.status_code)
        self.assertIn("No speech was detected", response.text)

    def test_recorded_voice_passes_the_selected_language_to_transcription(self):
        with patch(
            "app.ai.voice.transcribe",
            return_value=("I have a cough", {"language_hint": "en", "engine": "fixture"}),
        ) as transcribe:
            response = self.client.post(
                "/api/v1/ai/voice/transcribe",
                data={"language": "en"},
                files={"audio": ("recording.wav", silent_wav(), "audio/wav")},
                headers=self._account(),
            )
        self.assertEqual(200, response.status_code)
        self.assertEqual("en", response.json()["language"])
        self.assertTrue(response.json()["needs_confirmation"])
        self.assertEqual("en", transcribe.call_args.kwargs["language"])

    def test_the_voice_endpoint_requires_authentication(self):
        response = self.client.post(
            "/api/v1/ai/voice/transcribe",
            files={"audio": ("clip.wav", silent_wav(), "audio/wav")},
        )
        self.assertEqual(401, response.status_code)

    def test_the_follow_up_endpoint_accepts_an_empty_description_with_an_image(self):
        """An image screening screen has no typed symptoms yet. The image
        type selects the questions; it supplies none of the symptoms."""
        headers = self._account()
        response = self.client.post(
            "/api/v1/ai/triage/follow-up",
            json={"symptoms": "", "modality": "image", "image_kind": "skin"},
            headers=headers,
        )
        self.assertEqual(200, response.status_code)
        body = response.json()
        self.assertEqual([], body["symptoms_detected"])
        self.assertTrue(body["questions"])

    def test_the_follow_up_endpoint_refuses_an_empty_request(self):
        """Without a description, an observation or an image type there is
        nothing to ask about, and an empty interview is not a safe answer."""
        headers = self._account()
        response = self.client.post(
            "/api/v1/ai/triage/follow-up",
            json={"symptoms": ""},
            headers=headers,
        )
        self.assertEqual(422, response.status_code)


    def test_the_web_interview_can_ask_a_page_of_questions(self):
        headers = self._account()
        for path in ("/api/v1/ai/triage/follow-up", "/api/v1/triage/follow-up"):
            grouped = self.client.post(path, json={"symptoms": "I have chest tightness", "grouped": True}, headers=headers)
            single = self.client.post(path, json={"symptoms": "I have chest tightness"}, headers=headers)
            self.assertEqual(200, grouped.status_code, grouped.text)
            self.assertEqual(
                ["symptom:shortness_of_breath", "symptom:sweating"],
                [question["id"] for question in grouped.json()["questions"]],
            )
            self.assertTrue(grouped.json()["progress"]["grouped"])
            self.assertEqual(1, len(single.json()["questions"]))

if __name__ == "__main__":
    unittest.main()
