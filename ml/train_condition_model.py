"""Train an advisory multilingual condition ranker.

This model is a supporting signal only. The serving differential remains the
auditable symptom-weight/prior model and deterministic red flags always win.
"""
from __future__ import annotations

import json
from pathlib import Path
import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.pipeline import FeatureUnion, Pipeline

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "triage" / "condition_multilingual_dataset.csv"
ART = ROOT / "backend" / "app" / "ai" / "artifacts"


def main() -> None:
    frame = pd.read_csv(DATA)
    train, test = frame[frame.split == "train"], frame[frame.split == "test"]
    features = FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=2, sublinear_tf=True)),
    ])
    model = Pipeline([
        ("features", features),
        ("classifier", LogisticRegression(max_iter=1400, class_weight="balanced", random_state=42)),
    ])
    model.fit(train.text, train.condition)
    pred = model.predict(test.text)
    metrics = {
        "macro_f1": round(float(f1_score(test.condition, pred, average="macro")), 4),
        "accuracy": round(float(accuracy_score(test.condition, pred)), 4),
        "train_rows": len(train), "test_rows": len(test),
        "conditions": int(frame.condition.nunique()), "role": "advisory_only",
        "safety_authority": "deterministic_red_flags_and_differential",
    }
    ART.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, ART / "condition_model.joblib")
    (ART / "condition_model_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
