"""Train and audit research rankers with symptom combinations held out."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

import joblib
import pandas as pd
from scipy.optimize import minimize_scalar
from scipy.special import softmax
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, log_loss
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "triage"
OUT = ROOT / ".tmp" / "condition-model-audit"


def normalize(text: str) -> str:
    return re.sub(r"[\s,।]+", " ", unicodedata.normalize("NFKC", text).casefold()).strip()


def split_bucket(symptoms: str) -> int:
    key = "|".join(sorted(set(symptoms.split("|"))))
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % 10


def audit(filename: str, label: str) -> None:
    frame = pd.read_csv(DATA / filename).dropna(subset=["text", "symptoms", label])
    frame["normalized"] = frame.text.map(normalize)
    frame["bucket"] = frame.symptoms.map(split_bucket)
    # The same visible note may be emitted from different templates or labels.
    # Keep it in one partition globally and count ambiguous held-out notes.
    same_partition = frame.groupby("normalized").bucket.transform("nunique") == 1
    frame = frame[same_partition]
    frame = frame.drop_duplicates(["normalized", label])
    train, val, test = (
        frame[mask] for mask in (frame.bucket < 8, frame.bucket == 8, frame.bucket == 9)
    )
    model = make_pipeline(
        TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=2, max_features=40000),
        LogisticRegression(max_iter=600, class_weight="balanced", random_state=42),
    )
    model.fit(train.text, train[label])
    labels = model.classes_
    val_known = val[val[label].isin(labels)]
    val_logits = model.decision_function(val_known.text)
    temperature = minimize_scalar(
        lambda value: log_loss(
            val_known[label], softmax(val_logits / value, axis=1), labels=labels
        ),
        bounds=(0.25, 10),
        method="bounded",
    ).x
    logits = model.decision_function(test.text)
    probabilities = softmax(logits / temperature, axis=1)
    predicted = labels[probabilities.argmax(axis=1)]
    known_mask = test[label].isin(labels)
    ambiguous = test.groupby("normalized")[label].transform("nunique") > 1
    metrics = {
        "evaluation_scope": "synthetic_only",
        "partition_rows": {"train": len(train), "validation": len(val), "test": len(test)},
        "labels_absent_from_training": sorted(set(frame[label]) - set(labels)),
        "labels_absent_from_test": sorted(set(frame[label]) - set(test[label])),
        "temperature": float(temperature),
        "test_log_loss_raw_known_classes": log_loss(
            test.loc[known_mask, label], softmax(logits[known_mask], axis=1), labels=labels
        ),
        "test_log_loss_calibrated_known_classes": log_loss(
            test.loc[known_mask, label], probabilities[known_mask], labels=labels
        ),
        "ambiguous_test_rows": int(ambiguous.sum()),
        "ambiguous_test_high_confidence_rows": int(
            (ambiguous & (probabilities.max(axis=1) >= 0.8)).sum()
        ),
        "by_condition": classification_report(
            test[label], predicted, output_dict=True, zero_division=0
        ),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    stem = Path(filename).stem
    joblib.dump({"model": model, "temperature": temperature}, OUT / f"{stem}.joblib")
    (OUT / f"{stem}.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        stem,
        metrics["partition_rows"],
        "macro-F1",
        metrics["by_condition"]["macro avg"]["f1-score"],
        flush=True,
    )


if __name__ == "__main__":
    audit("condition_multilingual_dataset.csv", "condition")
    audit("global_disease_augmented.csv", "label")
