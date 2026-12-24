# -*- coding: utf-8 -*-
"""Fold clinician feedback back into the triage model.

Closes the learning loop using only ``triage_sessions`` rows reviewed by a
**verified doctor**. General product feedback is valuable for UX work but is
not a clinical label and must never train triage.

Usage (from the repository root):

    python ml/retrain_from_feedback.py [--min-rows 25] [--dry-run]

Safeguards, in order of importance:

1. Corrections only ever enter the **training** split. Letting them reach the
   test split would let the model be judged on the very examples it was just
   handed, and the reported score would stop meaning anything.
2. The retrained artifact is written to a temporary location and only promoted
   if it does not regress. A feedback batch that makes triage worse must not
   reach patients simply because it was the most recent run.
3. Emergency recall is gated separately and more tightly than overall accuracy,
   because missing a red flag is not the same kind of error as mislabelling a
   mild case.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.database import SessionLocal  # noqa: E402
from app.models.doctor import Doctor  # noqa: E402
from app.models.triage_session import TriageSession  # noqa: E402

CSV = ROOT / "data" / "triage" / "symptom_triage_dataset.csv"
ARTIFACTS = ROOT / "backend" / "app" / "ai" / "artifacts"
METRICS = ARTIFACTS / "triage_metrics.json"
MODEL = ARTIFACTS / "triage_model.joblib"
# Everything the training writes. A rejected retrain puts all of them back, so
# the scores and thresholds always describe the model that is served.
MODEL_FILES = (
    MODEL, METRICS, ARTIFACTS / "triage_decision.json", ARTIFACTS / "triage_confusion.csv",
)

# A retrain may lose this much overall macro-F1 before it is rejected.
MACRO_F1_TOLERANCE = 0.01
# Emergency recall may not fall at all: under-triaging a red flag is the one
# failure mode with irreversible consequences.
LEVEL5_RECALL_TOLERANCE = 0.0
# Nor may more urgent cases be rated too low.
UNDER_TRIAGE_TOLERANCE = 0


def collect_corrections(min_rows: int) -> pd.DataFrame:
    """Gather verified-clinician corrections, de-duplicated by text."""
    db = SessionLocal()
    try:
        reviewed = (
            db.query(TriageSession)
            .join(Doctor, TriageSession.reviewed_by == Doctor.id)
            .filter(
                TriageSession.clinician_level.isnot(None),
                TriageSession.input_text.isnot(None),
                Doctor.verification_status.is_(True),
            )
            .all()
        )
    finally:
        db.close()

    records = [
        {
            "text": row.input_text,
            "triage_level": int(row.clinician_level),
            "age": row.age_years if row.age_years is not None else "",
            "source": "clinician_review",
        }
        for row in reviewed
    ]

    frame = pd.DataFrame(records)
    if frame.empty:
        return frame

    frame = frame[frame["triage_level"].between(1, 5)]
    return frame.drop_duplicates(subset="text", keep="last")


def read_metrics() -> dict:
    if not METRICS.exists():
        return {}
    return json.loads(METRICS.read_text(encoding="utf-8"))


def _backup() -> dict[Path, Path]:
    """Copy the corpus and every model file aside; returns original -> copy."""
    backups = {}
    for path in (CSV, *MODEL_FILES):
        if path.exists():
            copy = path.with_name(path.name + ".bak")
            shutil.copy2(path, copy)
            backups[path] = copy
    return backups


def _restore(backups: dict[Path, Path]) -> None:
    """Put the previous corpus and model files back, leaving no stray files."""
    for original, copy in backups.items():
        if copy.exists():
            shutil.copy2(copy, original)
    _discard(backups)


def _discard(backups: dict[Path, Path]) -> None:
    for copy in backups.values():
        copy.unlink(missing_ok=True)


def rejections(baseline: dict, updated: dict) -> list[str]:
    """Why a retrained model may not replace the served one (empty: it may)."""
    reasons = []
    if updated.get("test_macro_f1", 0.0) < baseline.get("test_macro_f1", 0.0) - MACRO_F1_TOLERANCE:
        reasons.append(f"macro-F1 fell by more than {MACRO_F1_TOLERANCE}")
    if updated.get("level5_recall", 0.0) < baseline.get("level5_recall", 0.0) - LEVEL5_RECALL_TOLERANCE:
        reasons.append("emergency recall regressed")
    before_under = baseline.get("under_triage_count")
    after_under = updated.get("under_triage_count")
    if before_under is not None and after_under is not None and (
        after_under > before_under + UNDER_TRIAGE_TOLERANCE
    ):
        reasons.append("more urgent cases were rated too low")
    return reasons


def main(min_rows: int, dry_run: bool) -> None:
    if not CSV.exists():
        raise SystemExit(
            f"missing {CSV} - run ml/generate_triage_dataset.py first"
        )

    corrections = collect_corrections(min_rows)
    if corrections.empty:
        print("No clinician corrections recorded yet; nothing to retrain on.")
        return

    corpus = pd.read_csv(CSV)
    fresh = corrections[~corrections["text"].isin(corpus["text"])]

    if len(fresh) < min_rows:
        print(
            f"Only {len(fresh)} new corrections available "
            f"(threshold {min_rows}); skipping retrain."
        )
        return

    print(f"{len(fresh)} new corrections:")
    print(fresh["source"].value_counts().to_string())
    print(fresh["triage_level"].value_counts().sort_index().to_string())

    if dry_run:
        print("\nDry run: corpus and artifacts left untouched.")
        return

    baseline = read_metrics()
    backups = _backup()

    additions = pd.DataFrame(
        {
            "text": fresh["text"],
            "language": "clinician",
            "symptoms": "",
            "duration_days": "",
            "qualifier": "",
            "age": fresh["age"],
            "triage_level": fresh["triage_level"],
            # Corrections train the model; they never grade it.
            "split": "train",
        }
    )

    combined = pd.concat([corpus, additions[corpus.columns]], ignore_index=True)
    combined.to_csv(CSV, index=False)
    print(f"\nCorpus grew from {len(corpus)} to {len(combined)} rows. Retraining...")

    try:
        subprocess.run(
            [sys.executable, str(ROOT / "ml" / "train_triage_model.py")],
            check=True,
        )
    except subprocess.CalledProcessError:
        _restore(backups)
        raise SystemExit("Training failed; corpus and model restored.")

    updated = read_metrics()

    before_f1 = baseline.get("test_macro_f1", 0.0)
    after_f1 = updated.get("test_macro_f1", 0.0)
    before_recall = baseline.get("level5_recall", 0.0)
    after_recall = updated.get("level5_recall", 0.0)

    print(f"\nmacro-F1       {before_f1:.4f} -> {after_f1:.4f}")
    print(f"L5 recall      {before_recall:.4f} -> {after_recall:.4f}")

    print(f"under-rated    {baseline.get('under_triage_count')} -> {updated.get('under_triage_count')}")

    rejected = rejections(baseline, updated)
    if rejected:
        _restore(backups)
        print("\nREJECTED: " + "; ".join(rejected))
        print("Corpus and previous model restored. Review the corrections "
              "before retrying.")
        raise SystemExit(1)

    _discard(backups)
    print("\nAccepted: new model promoted.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-rows", type=int, default=25)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="report what would be used without touching the corpus",
    )
    arguments = parser.parse_args()
    main(arguments.min_rows, arguments.dry_run)
