"""A rejected clinician-feedback retrain leaves every triage artifact as it was."""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

ROOT = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("retrain_from_feedback", ROOT / "ml" / "retrain_from_feedback.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RestoreTests(unittest.TestCase):
    def test_a_rejected_retrain_restores_the_model_its_scores_and_its_thresholds(self):
        retrain = _load()
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            files = {name: folder / name for name in (
                "triage_model.joblib", "triage_metrics.json", "triage_decision.json", "triage_confusion.csv",
            )}
            for path in files.values():
                path.write_text("before", encoding="utf-8")
            corpus = folder / "corpus.csv"
            corpus.write_text("before", encoding="utf-8")
            retrain.CSV = corpus
            retrain.MODEL_FILES = tuple(files.values())

            backups = retrain._backup()
            for path in (*files.values(), corpus):
                path.write_text("rejected", encoding="utf-8")
            retrain._restore(backups)

            for path in (*files.values(), corpus):
                self.assertEqual("before", path.read_text(encoding="utf-8"), path.name)
            self.assertFalse(any(backup.exists() for backup in backups.values()))

    def test_more_under_rated_cases_reject_a_retrain(self):
        retrain = _load()
        baseline = {"test_macro_f1": 0.94, "level5_recall": 1.0, "under_triage_count": 36}
        self.assertEqual([], retrain.rejections(baseline, dict(baseline)))
        worse = {**baseline, "under_triage_count": 40}
        self.assertIn("more urgent cases were rated too low", retrain.rejections(baseline, worse))
        self.assertTrue(retrain.rejections(baseline, {**baseline, "level5_recall": 0.98}))
        self.assertTrue(retrain.rejections(baseline, {**baseline, "test_macro_f1": 0.92}))


if __name__ == "__main__":
    unittest.main()
