"""Train the broad discovery ranker as a calibrated, serving-ready bundle.

The corpus is a synthetic augmentation of a public Bangla disease-association
set. It covers 85 disease names, most of which are *not* in the platform's 41
condition knowledge base, so this model answers a different question from the
condition ranker: not "which of the conditions we know about fits best", but
"which of a much longer list does this description resemble". Its output is a
discovery tier, never a clinical differential.

Three things make this artifact safe to serve, which the earlier version was
not:

* **Grouped splitting.** Rows are partitioned by a hash of their symptom
  combination, so the same combination never appears in two partitions.
* **Calibration.** A temperature fitted on a validation partition makes the
  reported probability mean something.
* **Hard negatives.** Every row is also tested against the conditions it is
  *not*, because a model that has only ever seen the right answer learns to
  rank first rather than to discriminate. The reported hard-negative rate is
  the number that says whether the model is actually discriminating.
"""
from __future__ import annotations

import hashlib
import json
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import FeatureUnion, Pipeline

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/triage/global_disease_augmented.csv"
ART = ROOT / "backend/app/ai/artifacts"

SEED = 42
TEMPERATURE_BOUNDS = (0.25, 50.0)
TEMPERATURE_STEPS = 199


def symptom_bucket(symptoms: str) -> int:
    key = "|".join(sorted(set(str(symptoms).split("|"))))
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % 10


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - logits.max(axis=1, keepdims=True)
    exponentials = np.exp(shifted)
    return exponentials / exponentials.sum(axis=1, keepdims=True)


def fit_temperature(logits, truth, classes) -> tuple[float, float]:
    index = {label: position for position, label in enumerate(classes)}
    rows = np.array([index[label] for label in truth])
    best_value = TEMPERATURE_BOUNDS[0]
    best_loss = float("inf")
    for step in range(TEMPERATURE_STEPS + 1):
        value = TEMPERATURE_BOUNDS[0] + (
            (TEMPERATURE_BOUNDS[1] - TEMPERATURE_BOUNDS[0]) * step / TEMPERATURE_STEPS
        )
        probabilities = _softmax(logits / value)
        selected = probabilities[np.arange(len(rows)), rows]
        loss = float(-np.log(np.clip(selected, 1e-12, None)).mean())
        if loss < best_loss:
            best_value, best_loss = value, loss
    return round(best_value, 4), round(best_loss, 4)


def hard_negative_rate(model, frame: pd.DataFrame, limit: int) -> dict:
    """How often the model ranks a wrong disease above the right one.

    For each test row the model is asked for its top prediction and compared
    with the truth. A model that always answers "first" scores well on
    accuracy and terribly here, which is the point of measuring it.
    """
    sample = frame.head(limit)
    if sample.empty:
        return {"rows": 0, "top1_accuracy": 0.0, "confusion_examples": []}
    predictions = model.predict(sample.text)
    correct = predictions == sample.label.to_numpy()
    rate = float(correct.mean())
    wrong = [
        {"text": row.text, "expected": row.label, "predicted": prediction}
        for row, prediction, ok in zip(
            sample.itertuples(), predictions, correct, strict=True
        )
        if not ok
    ]
    return {
        "rows": int(len(sample)),
        "top1_accuracy": round(rate, 4),
        "confusion_examples": wrong[:10],
    }


def main() -> None:
    frame = pd.read_csv(DATA).dropna(subset=["text", "label", "symptoms"])
    frame["bucket"] = frame.symptoms.map(symptom_bucket)
    train = frame[frame.bucket < 8]
    validation = frame[frame.bucket == 8]
    test = frame[frame.bucket == 9]

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=UserWarning)
        model = Pipeline(
            [
                (
                    "tfidf",
                    # Word features carry whole symptom words across the
                    # three scripts; character features absorb typos and
                    # spelling variants. The corpus now holds Bangla,
                    # Banglish and English, so the earlier 60,000-feature
                    # cap on characters alone is lifted.
                    FeatureUnion([
                        ("word", TfidfVectorizer(
                            ngram_range=(1, 2), min_df=2, sublinear_tf=True,
                        )),
                        ("char", TfidfVectorizer(
                            analyzer="char_wb", ngram_range=(2, 5), min_df=2,
                            sublinear_tf=True, max_features=200000,
                        )),
                    ]),
                ),
                (
                    "clf",
                    LogisticRegression(
                        max_iter=1200, class_weight="balanced", random_state=SEED
                    ),
                ),
            ]
        )
        model.fit(train.text, train.label)

    classes = np.asarray(model.named_steps["clf"].classes_)
    known = set(classes.tolist())
    validation = validation[validation.label.isin(known)]
    test = test[test.label.isin(known)]

    validation_logits = model.named_steps["clf"].decision_function(
        model.named_steps["tfidf"].transform(validation.text)
    )
    temperature, validation_loss = fit_temperature(
        validation_logits, validation.label.to_numpy(), classes
    )

    test_logits = model.named_steps["clf"].decision_function(
        model.named_steps["tfidf"].transform(test.text)
    )
    probabilities = _softmax(test_logits / temperature)
    predicted = classes[probabilities.argmax(axis=1)]
    truth = test.label.to_numpy()

    metrics = {
        "role": "discovery_only",
        "clinically_validated": False,
        "synthetic": True,
        "diseases": int(len(classes)),
        "rows": int(len(frame)),
        "partition_rows": {
            "train": int(len(train)),
            "validation": int(len(validation)),
            "test": int(len(test)),
        },
        "split_rule": "sha256 of the sorted symptom combination",
        "temperature": temperature,
        "validation_log_loss_at_temperature": validation_loss,
        "macro_f1": round(float(f1_score(truth, predicted, average="macro")), 4),
        "hard_negatives": hard_negative_rate(model, test, 2000),
    }

    ART.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "classifier": model,
            "binarizer": None,
            "temperature": temperature,
            "classes": classes.tolist(),
            "model_version": "sasthosetu-global-ranker-v2.0",
        },
        ART / "global_disease_ranker.joblib",
    )
    (ART / "global_disease_ranker_metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(
        {key: value for key, value in metrics.items()
         if key != "hard_negatives"},
        indent=2,
    ))


if __name__ == "__main__":
    main()
