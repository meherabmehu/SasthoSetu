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
                {"id", "title", "category", "source_url", "scope", "artifact", "records", "sha256"},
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
