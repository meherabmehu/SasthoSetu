"""Train an advisory question-ranking model on the synthetic interview corpus.

The serving path keeps deterministic safety priorities authoritative. This
artifact can only break ties among safe questions and is intentionally not
allowed to suppress a red-flag question.
"""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "triage" / "adaptive_followup_dataset.csv"
ART = ROOT / "backend" / "app" / "ai" / "artifacts"


def main() -> None:
    frame = pd.read_csv(DATA)
    frame["input"] = frame["text"].fillna("") + " [question] " + frame["question_id"].fillna("")
    split = frame.index % 10
    train, test = frame[split < 8], frame[split >= 8]
    model = Pipeline([
        ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=2)),
        ("classifier", LogisticRegression(max_iter=1200, class_weight="balanced", random_state=42)),
    ])
    # Learn which question id is associated with a presentation. The runtime
    # still applies its clinical priority and red-flag constraints first.
    model.fit(train["text"], train["question_id"])
    score = f1_score(test["question_id"], model.predict(test["text"]), average="macro")
    ART.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, ART / "followup_question_ranker.joblib")
    (ART / "followup_question_ranker_metrics.json").write_text(json.dumps({
        "macro_f1": round(float(score), 4), "train_rows": len(train), "test_rows": len(test),
        "seed": 42, "role": "advisory_tie_breaker_only",
    }, indent=2), encoding="utf-8")
    print(f"follow-up ranker macro-F1={score:.4f}")


if __name__ == "__main__":
    main()
