import csv
import io
import json
import sys
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pyarrow import parquet
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.models.docs_publication import DocsPublication, DocsPublicationVersion
from app.modules.docs import routes


class DataCatalogTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(routes.router)
        app.dependency_overrides[routes.get_db] = lambda: None
        self.client = TestClient(app)

    def test_exports_contain_the_same_allowlisted_metadata(self):
        state = SimpleNamespace(public_enabled=True, starts_at=None, ends_at=None)
        with patch.object(routes, "_publication", return_value=state):
            expected = self.client.get("/docs/data-catalog").json()["datasets"]
            csv_export = self.client.get("/docs/data-catalog?format=csv")
            jsonl = self.client.get("/docs/data-catalog?format=jsonl")
            columnar = self.client.get("/docs/data-catalog?format=parquet")
            invalid = self.client.get("/docs/data-catalog?format=xml")

        self.assertEqual(422, invalid.status_code)
        self.assertEqual(
            {"facility-registry", "hospital-rosters", "historical-dengue", "synthetic-interview"},
            {entry["id"] for entry in expected},
        )
        for entry in expected:
            self.assertEqual(
                {"id", "title", "category", "source_url", "scope", "artifact", "records", "sha256",
                 "source_owner", "reuse_status", "freshness", "record_unit"},
                set(entry),
            )
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
            self.assertGreater(entry["records"], 0)
        self.assertEqual(expected, [json.loads(line) for line in jsonl.text.splitlines()])
        self.assertEqual(expected, parquet.read_table(io.BytesIO(columnar.content)).to_pylist())
        self.assertEqual(
            [{**row, "records": str(row["records"])} for row in expected],
            list(csv.DictReader(io.StringIO(csv_export.text))),
        )

    def test_downloads_obey_the_docs_publication_window(self):
        for state in (
            SimpleNamespace(public_enabled=False, starts_at=None, ends_at=None),
            SimpleNamespace(public_enabled=True, starts_at=None,
                            ends_at=datetime(2000, 1, 1, tzinfo=timezone.utc)),
        ):
            with patch.object(routes, "_publication", return_value=state):
                for format_name in ("json", "csv", "jsonl", "parquet"):
                    response = self.client.get("/docs/data-catalog", params={"format": format_name})
                    self.assertEqual(404, response.status_code)
                    self.assertEqual("no-store", response.headers["cache-control"])

    def test_other_formats_work_without_the_optional_parquet_dependency(self):
        state = SimpleNamespace(public_enabled=True, starts_at=None, ends_at=None)
        with patch.object(routes, "_publication", return_value=state):
            with patch.dict(sys.modules, {"pyarrow": None}):
                self.assertEqual(503, self.client.get("/docs/data-catalog?format=parquet").status_code)
                self.assertEqual(200, self.client.get("/docs/data-catalog?format=csv").status_code)


class DocsPublicationWorkflowTests(unittest.TestCase):
    def test_production_first_publication_uses_next_dhaka_judging_window(self):
        engine = create_engine("sqlite://")
        DocsPublication.__table__.create(engine)
        self.addCleanup(engine.dispose)
        now = datetime(2026, 12, 14, tzinfo=timezone.utc)
        with (
            Session(engine) as db,
            patch.object(routes, "settings", SimpleNamespace(app_env="production")),
            patch.object(routes, "_now", return_value=now),
        ):
            row = routes._publication(db)
            self.assertEqual("2027-06-09T18:00:00+00:00", routes._timestamp(row.starts_at))
            self.assertEqual("2027-06-14T17:59:59.999999+00:00", routes._timestamp(row.ends_at))
            self.assertFalse(routes._is_public(row))

    def test_private_draft_publication_and_history_are_separate(self):
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
        )
        DocsPublication.__table__.create(engine)
        DocsPublicationVersion.__table__.create(engine)
        self.addCleanup(engine.dispose)

        def test_db():
            with Session(engine) as db:
                yield db

        app = FastAPI()
        app.include_router(routes.router)
        app.dependency_overrides[routes.get_db] = test_db
        app.dependency_overrides[routes.require_admin] = lambda: {"user_id": "admin-fixture"}
        client = TestClient(app)
        content = {
            "team_name": "Review fixture",
            "team": [{"name": "QA reviewer", "role": "Quality review"}],
            "sections": {"vision": "New content", "architecture_steps": "Input\nReviewed output"},
            "section_order": ["engineering", "judge"],
        }

        with patch.object(routes, "_live_state", return_value={}):
            draft = client.put("/admin/docs/draft", json={"expected_version": 1, "content": content})
            self.assertEqual(200, draft.status_code)
            public = client.get("/docs/public").json()
            self.assertEqual(1, public["version"])
            self.assertNotIn("draft", public)
            self.assertNotEqual(content["team_name"], public["content"]["team_name"])
            self.assertNotIn("QA reviewer", client.get("/docs/export").json()["content"])
            self.assertEqual(content["team_name"], client.get("/admin/docs/config").json()["draft"]["team_name"])

            publish = {"public_enabled": True, "content": content, "expected_version": 1}
            self.assertEqual(200, client.put("/admin/docs/config", json=publish).status_code)
            self.assertEqual(409, client.put("/admin/docs/config", json=publish).status_code)
            self.assertEqual(409, client.put("/admin/docs/draft", json={"expected_version": 1, "content": content}).status_code)
            self.assertEqual(content["team_name"], client.get("/docs/public").json()["content"]["team_name"])
            self.assertIsNone(client.get("/admin/docs/config").json()["draft"])
            self.assertEqual(content["team_name"], client.get("/admin/docs/versions/2").json()["content"]["team_name"])
            self.assertEqual(content["section_order"], client.get("/docs/public").json()["content"]["section_order"])
            self.assertNotEqual(content["team_name"], client.get("/admin/docs/versions/1").json()["content"]["team_name"])
            exported = client.get("/docs/export?format=json").json()
            self.assertEqual(client.get("/docs/public").json(), exported)
            self.assertIn("QA reviewer", client.get("/docs/export").json()["content"])

            disabled = {**publish, "expected_version": 2, "public_enabled": False}
            self.assertEqual(200, client.put("/admin/docs/config", json=disabled).status_code)
            unavailable = client.get("/docs/export")
            self.assertEqual(404, unavailable.status_code)
            self.assertEqual("no-store", unavailable.headers["cache-control"])
