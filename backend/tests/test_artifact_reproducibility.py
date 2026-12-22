"""The committed artifacts must be reproducible from source.

A deployment rebuilds these files and the repository carries the result. If a
rebuild produces different bytes, every CI run shows a diff that means
nothing, and the committed artifact can no longer be trusted as the thing the
pipeline produces.

Two separate causes have been fixed here, and both are guarded:

* The question corpus iterated a set of symptom names. A set iterates in an
  order that depends on the interpreter's hash seed, so the file came out
  reordered on every run. The order reaches the patient: the interview index
  keeps the first entry per language, so a symptom shared by several
  diseases inherited whichever disease was written first.
* scikit-learn caches ``id(self.stop_words)`` on its fitted vectorizers. That
  is a process memory address, so the pickled triage model carried a
  different address on every rebuild even though the model was identical.
"""
import csv
import hashlib
import io
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ML = ROOT / "ml"
ARTIFACTS = ROOT / "backend" / "app" / "ai" / "artifacts"

sys.path.insert(0, str(ML))

from runtime import strip_stop_word_address  # noqa: E402


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_generator(script: str, seed: str) -> str:
    """Run a generator under a fixed hash seed and return the artifact hash."""
    environment = {**os.environ, "PYTHONHASHSEED": seed}
    completed = subprocess.run(
        [sys.executable, str(ML / script)],
        capture_output=True,
        cwd=str(ROOT),
        env=environment,
    )
    if completed.returncode != 0:
        raise AssertionError(
            f"{script} failed under PYTHONHASHSEED={seed}:\n"
            + completed.stderr.decode("utf-8", "replace")[-2000:]
        )
    return digest(ARTIFACTS / "global_question_dataset.csv")


class ReproducibleArtifactTests(unittest.TestCase):
    def test_the_question_corpus_is_the_same_under_any_hash_seed(self):
        """The corpus must not depend on the interpreter's hash seed.

        Set iteration order is hash-seed dependent, and the corpus is built
        from a set of symptom names. If it is not sorted, the file is
        reordered on every run and the disease a shared symptom is tagged
        with changes with it.
        """
        first = run_generator("generate_global_question_dataset.py", "0")
        second = run_generator("generate_global_question_dataset.py", "1")
        third = run_generator("generate_global_question_dataset.py", "2")

        self.assertEqual(
            first, second,
            "the question corpus changed when the interpreter's hash seed "
            "changed; a set is being iterated without being sorted",
        )
        self.assertEqual(first, third)

    def test_the_committed_question_corpus_matches_a_fresh_build(self):
        """What is committed must be what the generator produces.

        The corpus is read at request time, so a committed file that no
        longer matches the generator is a file nobody can reproduce.
        """
        committed = subprocess.run(
            ["git", "show",
             "HEAD:backend/app/ai/artifacts/global_question_dataset.csv"],
            capture_output=True,
            cwd=str(ROOT),
        )
        if committed.returncode != 0:
            self.skipTest("the corpus is not committed in this checkout")

        committed_rows = list(
            csv.DictReader(io.StringIO(committed.stdout.decode("utf-8")))
        )
        current_rows = list(
            csv.DictReader(
                io.StringIO(
                    (ARTIFACTS / "global_question_dataset.csv").read_text(
                        encoding="utf-8"
                    )
                )
            )
        )

        self.assertEqual(
            len(committed_rows), len(current_rows),
            "the rebuilt corpus has a different number of rows",
        )

        def key(row):
            return (
                row["disease"], row["symptom"], row["language"],
                row["question"], row["positive_answer"], row["negative_answer"],
            )

        self.assertEqual(
            {key(row) for row in committed_rows},
            {key(row) for row in current_rows},
            "the rebuilt corpus holds different questions than the committed one",
        )
        self.assertEqual(
            [key(row) for row in committed_rows],
            [key(row) for row in current_rows],
            "the rebuilt corpus holds the same questions in a different order; "
            "the interview index keeps the first entry per language, so the "
            "order decides which disease a shared symptom is tagged with",
        )

    def test_the_triage_model_carries_no_pickled_memory_address(self):
        """The committed model must not embed a process memory address.

        scikit-learn stores `id(self.stop_words)` on its fitted vectorizers.
        That address changes between runs, so the pickled artifact differs
        on every rebuild even though the model is identical.
        """
        import joblib

        model_path = ARTIFACTS / "triage_model.joblib"
        if not model_path.exists():
            self.skipTest("the triage model is not built in this checkout")

        model = joblib.load(model_path)
        carriers = []

        def walk(obj, depth=0):
            if depth > 12:
                return
            state = getattr(obj, "__dict__", None)
            if not isinstance(state, dict):
                return
            if "_stop_words_id" in state:
                carriers.append(obj)
            for value in list(state.values()):
                if isinstance(value, (list, tuple)):
                    for item in value:
                        walk(item, depth + 1)
                elif isinstance(value, dict):
                    for item in value.values():
                        walk(item, depth + 1)
                elif hasattr(value, "__dict__"):
                    walk(value, depth + 1)

        for calibrated in getattr(model, "calibrated_classifiers_", []):
            walk(calibrated.estimator)
        walk(getattr(model, "estimator", None))

        self.assertEqual(
            [], carriers,
            "the model carries sklearn's cached stop-word address; "
            "strip_stop_word_address must run before it is dumped",
        )

    def test_stripping_reaches_nested_transformers_and_handles_shared_objects(self):
        from types import SimpleNamespace

        vectorizer = SimpleNamespace(_stop_words_id=123)
        transforms = {"stages": [("word", vectorizer), ("shared", vectorizer)]}
        transforms["cycle"] = transforms
        model = SimpleNamespace(estimator=SimpleNamespace(transforms=transforms))
        self.assertEqual(1, strip_stop_word_address(model))
        self.assertEqual(0, strip_stop_word_address(model))

    def test_stripping_the_address_does_not_change_the_model(self):
        """Removing the address must leave the model answering the same."""
        import joblib
        import numpy as np
        import pandas as pd

        model_path = ARTIFACTS / "triage_model.joblib"
        corpus = ROOT / "data" / "triage" / "symptom_triage_dataset.csv"
        if not model_path.exists() or not corpus.exists():
            self.skipTest("the triage model or its corpus is not built here")

        texts = []
        with corpus.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                texts.append(row["text"])
                if len(texts) >= 500:
                    break
        frame = pd.DataFrame({"text": texts, "age": [30] * len(texts)})

        original = joblib.load(model_path)
        stripped = joblib.load(model_path)
        strip_stop_word_address(stripped)

        self.assertTrue(
            (original.predict(frame) == stripped.predict(frame)).all(),
            "stripping the address changed what the model predicts",
        )
        self.assertLess(
            float(np.abs(
                original.predict_proba(frame) - stripped.predict_proba(frame)
            ).max()),
            1e-12,
            "stripping the address changed the model's probabilities",
        )


if __name__ == "__main__":
    unittest.main()
