# -*- coding: utf-8 -*-
"""Two things the admin page shows must work on a server, not only on a laptop."""
import os
import subprocess
import tempfile
import unittest
import uuid
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from unittest.mock import patch

os.environ["APP_ENV"] = "test"
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_demo_forecast.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.ai import surge_service  # noqa: E402
from app.core.dependencies import get_db  # noqa: E402
from app.core.security import get_current_user  # noqa: E402
from app.main import app  # noqa: E402
from app.models.ai_inference_event import AIInferenceEvent  # noqa: E402
from app.models.base import Base  # noqa: E402
from app.models.user import User  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
HISTORY = "data/surge/bed_utilization.csv.gz"


class DemoForecastTests(unittest.TestCase):
    def test_the_history_is_committed(self):
        """The plain CSV is git-ignored, so a deployment only has this copy."""
        tracked = subprocess.run(
            ["git", "ls-files", HISTORY], capture_output=True, text=True, cwd=ROOT,
        )
        if tracked.returncode != 0:
            self.skipTest("not a git checkout")
        self.assertEqual(HISTORY, tracked.stdout.strip())

    def test_the_server_image_includes_the_history(self):
        """.dockerignore decides what reaches the server; the last match wins."""
        included = True
        for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines():
            rule = line.strip()
            if not rule or rule.startswith("#"):
                continue
            pattern = rule.lstrip("!").rstrip("/")
            parents = [HISTORY, *(str(p) for p in PurePosixPath(HISTORY).parents if str(p) != ".")]
            if any(fnmatchcase(path, pattern) for path in parents):
                included = rule.startswith("!")
        self.assertTrue(included, ".dockerignore keeps the forecast history out of the image")

    def test_the_forecast_runs_from_the_committed_copy_alone(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "surge"
            target.mkdir()
            (target / "bed_utilization.csv.gz").write_bytes((ROOT / HISTORY).read_bytes())
            surge_service._history.cache_clear()
            try:
                with patch.object(surge_service, "_DATA_DIR", Path(folder)):
                    for code in ("H001", "H002", "H003", "H004", "H005"):
                        self.assertTrue(surge_service.forecast(code)["wards"], code)
            finally:
                surge_service._history.cache_clear()


class TriageTelemetryTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=engine)
        self.db = sessionmaker(bind=engine)()
        user = User(id=uuid.uuid4().hex, full_name="Test", email="t@example.com", phone="01700000099",
                    password_hash="unused", role="PATIENT", is_active=True, is_verified=True)
        self.db.add(user)
        self.db.commit()
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[get_current_user] = lambda: {"user_id": user.id, "role": "PATIENT"}
        self.addCleanup(self.db.close)
        self.addCleanup(app.dependency_overrides.clear)

    def _check(self):
        return TestClient(app).post(
            "/api/v1/triage/sessions", json={"symptoms": "chest pain and difficulty breathing", "age_years": 52},
        )

    def test_a_symptom_check_is_counted_without_its_text(self):
        self.assertEqual("EMERGENCY", self._check().json()["triage_level"])
        event = self.db.query(AIInferenceEvent).one()
        self.assertEqual(("triage", "EMERGENCY"), (event.feature, event.outcome))
        stored = " ".join(str(getattr(event, column.key)) for column in AIInferenceEvent.__table__.columns)
        self.assertNotIn("chest", stored)

    def test_the_patient_still_gets_a_result_when_counting_fails(self):
        with patch("app.modules.triage_sessions.routes.record_event", side_effect=RuntimeError("down")):
            response = self._check()
        self.assertEqual(200, response.status_code)
        self.assertEqual("EMERGENCY", response.json()["triage_level"])


if __name__ == "__main__":
    unittest.main()
