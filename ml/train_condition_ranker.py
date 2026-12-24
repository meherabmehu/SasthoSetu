"""Train the served condition ranker on canonical symptom sets.

Why a separate artifact
-----------------------
The research rankers audited in ``audit_condition_rankers.py`` read free text,
which is the wrong shape for serving: the runtime already knows the canonical symptom
identifiers, and it knows more of them than the note contains, because answers
to follow-up questions add symptoms after the note was written. A text model
cannot see those. This trainer therefore learns directly on the canonical
symptom set, which is exactly the representation the differential engine
works with.

Three properties matter more than a headline accuracy number:

* **Grouped splitting.** Rows are partitioned by a hash of their symptom
  combination, so the same combination never appears in two partitions. A
  random row split leaks the answer and inflates the score.
* **Calibration.** A temperature is fitted on a held-out validation partition
  and applied to the logits at serving time, so a reported 0.8 means 0.8 of
  these presentations, not merely "the top class".
* **Per-condition reporting.** A ranker that is good on average and blind on
  the febrile illnesses that dominate this platform's use is not useful, so
  every condition gets its own recall and its own calibration error.

The result is an advisory signal. The deterministic red-flag rules and the
transparent differential remain the safety authority; this model may reorder
candidates that the differential already produced and may add further
possibilities, but it can never remove one and can never raise a severity.
"""
from __future__ import annotations

import hashlib
import random
import json
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, log_loss
from sklearn.preprocessing import MultiLabelBinarizer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "triage" / "condition_multilingual_dataset.csv"
ART = ROOT / "backend" / "app" / "ai" / "artifacts"

SEED = 42
AUGMENTED_WEIGHT = 0.12
# Patients rarely report a textbook symptom set. They leave one out, or add a
# complaint that has nothing to do with the illness. A ranker fitted only on
# complete sets scored 0.93 top-1 on them but fell to 0.81 when one unrelated
# symptom was added. Each training row therefore also appears once with a
# symptom dropped and once with an unrelated symptom added, at a lower weight
# so the clean presentation still dominates. Only the training partition is
# varied; validation and test keep their original rows.
NOISE_WEIGHT = 0.5

# How far the temperature may scale the logits. The upper bound is generous
# because an over-confident model needs a large temperature before its
# reported probabilities mean anything; a narrow range would silently pin the
# fit at the boundary and ship an uncalibrated model.
TEMPERATURE_BOUNDS = (0.25, 50.0)
TEMPERATURE_STEPS = 199


def symptom_bucket(symptoms: str) -> int:
    """Deterministic partition for a symptom combination."""
    key = "|".join(sorted(set(symptoms.split("|"))))
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % 10


def noisy_variants(sets: list[list[str]], labels, weights, vocabulary, frequency, seed=SEED):
    """Copies of the training sets with one symptom missing or one added."""
    rng = random.Random(seed)
    out_sets, out_labels, out_weights = [], [], []
    for symptoms, label, weight in zip(sets, labels, weights, strict=True):
        if len(symptoms) >= 3:
            out_sets.append(rng.sample(symptoms, len(symptoms) - 1))
            out_labels.append(label)
            out_weights.append(weight * NOISE_WEIGHT)
        extra = rng.choices(vocabulary, weights=frequency, k=1)[0]
        if extra not in symptoms:
            out_sets.append([*symptoms, extra])
            out_labels.append(label)
            out_weights.append(weight * NOISE_WEIGHT)
    return out_sets, out_labels, out_weights


def robustness(classifier, binarizer, sets, truth, classes, vocabulary, seed=SEED + 1):
    """Top-1 and top-3 accuracy on complete, incomplete and noisy sets."""
    rng = random.Random(seed)
    variants = {
        "complete": sets,
        "one_missing": [s if len(s) < 3 else rng.sample(s, len(s) - 1) for s in sets],
        "one_unrelated_added": [[*s, rng.choice(vocabulary)] for s in sets],
    }
    result = {}
    for name, variant in variants.items():
        logits = classifier.decision_function(binarizer.transform(variant))
        order = np.argsort(-logits, axis=1)
        top1 = float((classes[order[:, 0]] == truth).mean())
        top3 = float(np.mean([truth[i] in classes[order[i, :3]] for i in range(len(truth))]))
        result[name] = {"top1": round(top1, 4), "top3": round(top3, 4)}
    return result


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - logits.max(axis=1, keepdims=True)
    exponentials = np.exp(shifted)
    return exponentials / exponentials.sum(axis=1, keepdims=True)


def fit_temperature(
    logits: np.ndarray, truth: np.ndarray, classes: np.ndarray
) -> tuple[float, float]:
    """Fit one temperature that minimises validation log-loss.

    A grid search is used rather than a gradient method because the objective
    is one-dimensional and the grid cannot diverge. The loss that minimises it
    is returned as well, because a temperature is meaningless without the
    error rate it was chosen against.
    """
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


def per_condition_calibration(
    truth: np.ndarray, probabilities: np.ndarray, classes: np.ndarray
) -> list[dict]:
    """Recall and calibration error for every condition that was tested."""
    index = {label: position for position, label in enumerate(classes)}
    predicted = classes[probabilities.argmax(axis=1)]
    report = []
    for label in sorted(set(truth.tolist())):
        position = index[label]
        is_case = truth == label
        case_count = int(is_case.sum())
        if case_count == 0:
            continue
        recall = float((predicted[is_case] == label).mean())
        confidence = probabilities[is_case, position]
        correctness = (predicted[is_case] == label).astype(float)
        # Expected calibration error over four confidence bands.
        error = 0.0
        for band_index in range(4):
            lower = band_index * 0.25
            upper = lower + 0.25
            band = (confidence >= lower) & (confidence <= upper)
            if not band.any():
                continue
            error += float(band.mean()) * abs(
                float(confidence[band].mean()) - float(correctness[band].mean())
            )
        report.append(
            {
                "condition": str(label),
                "support": case_count,
                "recall": round(recall, 4),
                "expected_calibration_error": round(error, 4),
                "mean_confidence": round(float(confidence.mean()), 4),
            }
        )
    return report


def main() -> None:
    frame = pd.read_csv(DATA).dropna(subset=["symptoms", "condition"])
    frame["bucket"] = frame.symptoms.map(symptom_bucket)
    # A condition whose every symptom combination hashes out of the training
    # buckets (a burn has only one) would never be learned: it is trained on
    # and has no held-out score, which the metrics say.
    trained_conditions = set(frame[frame.bucket < 8].condition)
    no_holdout = sorted(set(frame.condition) - trained_conditions)
    frame.loc[frame.condition.isin(no_holdout), "bucket"] = 0
    train = frame[frame.bucket < 8]
    validation = frame[frame.bucket == 8]
    test = frame[frame.bucket == 9]

    binarizer = MultiLabelBinarizer()
    binarizer.fit([str(value).split("|") for value in frame.symptoms])

    def vectorize(part: pd.DataFrame) -> np.ndarray:
        return binarizer.transform([str(value).split("|") for value in part.symptoms])

    train_sets = [str(value).split("|") for value in train.symptoms]
    weights = np.where(train.source.eq("augmented"), AUGMENTED_WEIGHT, 1.0) if "source" in train else np.ones(len(train))
    vocabulary = list(binarizer.classes_)
    counts = pd.Series([s for row in train_sets for s in row]).value_counts()
    frequency = [float(counts.get(symptom, 1)) for symptom in vocabulary]
    extra_sets, extra_labels, extra_weights = noisy_variants(
        train_sets, train.condition.tolist(), weights.tolist(), vocabulary, frequency
    )
    x_train = binarizer.transform(train_sets + extra_sets)
    y_train = np.concatenate([train.condition.to_numpy(), np.asarray(extra_labels)])
    weights = np.concatenate([weights, np.asarray(extra_weights)])

    with warnings.catch_warnings():
        # scikit-learn 1.5 passes a solver option that newer SciPy no longer
        # accepts. The optimiser still converges; the warning would otherwise
        # bury the metrics under several hundred lines.
        warnings.filterwarnings("ignore", category=UserWarning)
        classifier = LogisticRegression(
            max_iter=1200, class_weight="balanced", random_state=SEED
        )
        classifier.fit(x_train, y_train, sample_weight=weights)
    classes = np.asarray(classifier.classes_)

    # A condition that never appears in the training partition cannot be
    # predicted, so its rows are excluded from scoring and reported instead.
    # Silently scoring them would understate the model.
    known = set(classes.tolist())
    absent = sorted((set(validation.condition) | set(test.condition)) - known)
    validation = validation[validation.condition.isin(known)]
    test = test[test.condition.isin(known)]

    validation_logits = classifier.decision_function(vectorize(validation))
    temperature, validation_loss = fit_temperature(
        validation_logits, validation.condition.to_numpy(), classes
    )

    test_logits = classifier.decision_function(vectorize(test))
    raw_probabilities = _softmax(test_logits)
    calibrated = _softmax(test_logits / temperature)

    truth = test.condition.to_numpy()
    predicted = classes[calibrated.argmax(axis=1)]
    report = classification_report(truth, predicted, output_dict=True, zero_division=0)

    metrics = {
        "role": "advisory_ranker",
        "safety_authority": "deterministic_red_flags_and_differential",
        "clinically_validated": False,
        "training_data": "synthetic_multilingual_symptom_sets",
        "augmentation_sample_weight": AUGMENTED_WEIGHT if weights is not None else None,
        "rows_by_source": frame.source.value_counts().to_dict() if "source" in frame else {},
        "partition_rows": {
            "train": int(len(train)),
            "validation": int(len(validation)),
            "test": int(len(test)),
        },
        "split_rule": "sha256 of the sorted symptom combination",
        "conditions": int(len(classes)),
        "conditions_absent_from_training": absent,
        "conditions_without_held_out_cases": no_holdout,
        "symptom_features": int(len(binarizer.classes_)),
        "temperature": temperature,
        "validation_log_loss_at_temperature": validation_loss,
        "test_macro_f1": round(float(report["macro avg"]["f1-score"]), 4),
        "test_log_loss_raw": round(
            float(log_loss(truth, raw_probabilities, labels=classes)), 4
        ),
        "test_log_loss_calibrated": round(
            float(log_loss(truth, calibrated, labels=classes)), 4
        ),
        "noise_augmentation": {
            "weight": NOISE_WEIGHT,
            "rows_added": len(extra_sets),
            "partition": "train only",
        },
        "test_robustness": robustness(
            classifier, binarizer, [str(v).split("|") for v in test.symptoms],
            truth, classes, vocabulary,
        ),
        "per_condition": per_condition_calibration(truth, calibrated, classes),
    }

    ART.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "classifier": classifier,
            "binarizer": binarizer,
            "temperature": temperature,
            "classes": classes.tolist(),
            "model_version": "sasthosetu-condition-ranker-v2.1",
        },
        ART / "condition_ranker.joblib",
    )
    (ART / "condition_ranker_metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(
        {key: value for key, value in metrics.items() if key != "per_condition"},
        indent=2,
    ))


if __name__ == "__main__":
    main()
