"""Build acquisition variants, train quality screening and benchmark four clinical candidates."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from PIL import Image, ImageEnhance, ImageFilter, ImageOps
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import confusion_matrix, f1_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.ai.image_quality_model import ARTIFACT, MODALITIES, quality_vector  # noqa: E402
from app.ai.skin_features import extract_features  # noqa: E402

ART = ARTIFACT.parent
REAL = ROOT / "data" / "real"
DERIVED = ROOT / "data" / "synthetic" / "imaging_acquisition.csv.gz"
SEED = 8142
RESAMPLE = Image.Resampling.BILINEAR
PARTITIONS = {"train": 140, "validation": 45, "test": 65}
# The validation threshold alone was tuned on the same four collections the
# screen was built from. On 4,500 clean photographs from collections it never
# saw (DermNet, mpox, MSLD, PAD smartphone, TB films), that threshold rejected
# up to 2% of skin photographs, mostly small images on a white background. A
# floor of 0.8 brought every modality to 0.5% or less, while still catching
# about 98% of the generated defects.
REJECT_FLOOR = 0.8
SCREENS = {
    "skin": (REAL / "skin" / "images", ART / "skin_evaluation.csv", MODALITIES[0]),
    "chest_xray": (REAL / "imaging" / "chest_xray", REAL / "imaging" / "chest_xray_labels.csv", MODALITIES[1]),
    "dr": (REAL / "imaging" / "dr", ART / "dr_evaluation.csv", MODALITIES[2]),
    "oral": (REAL / "imaging" / "oral", ART / "oral_evaluation.csv", MODALITIES[3]),
}


def sources(paths, per_partition):
    directory, csv_path, _ = paths
    rows = pd.read_csv(csv_path, keep_default_na=False)
    rows = rows.rename(columns={"split": "partition", "finding": "label"})
    rows["partition"] = rows.partition.replace({"val": "validation"})
    if "component" in rows:
        eligible = rows[rows.partition.isin(per_partition)]
        assert eligible.groupby("component").partition.nunique().max() == 1, csv_path
    for partition, limit in per_partition.items():
        for _, group in rows[rows.partition.eq(partition)].groupby("label"):
            existing = group[group.file.map(lambda name: (directory / name).is_file())]
            if not len(existing):
                raise ValueError(f"No source files for {csv_path.name} / {partition} / {group.label.iloc[0]}")
            yield from existing.sample(min(limit, len(existing)), random_state=SEED).to_dict("records")


def jpg(image, quality):
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality)
    buffer.seek(0)
    with Image.open(buffer) as result:
        return result.copy()


def variants(image, rng, *, held_out):
    """Neutral variations keep disease labels. Severe ones train only acquisition quality."""
    size = 256
    factor = rng.uniform(0.86, 1.13)
    yield "original", image
    yield "benign_exposure", ImageEnhance.Brightness(image).enhance(factor)
    low = int(rng.integers(140, 190))
    neutral = image.resize((low, low), RESAMPLE).resize((size, size), RESAMPLE)
    yield "benign_rescale", jpg(neutral, int(rng.integers(65, 91)))
    dark = ImageEnhance.Brightness(image).enhance(rng.uniform(0.09, 0.27) if held_out else rng.uniform(0.07, 0.23))
    yield "dark", dark
    yield "bright", Image.blend(image, Image.new("RGB", image.size, "white"), rng.uniform(0.72, 0.94))
    yield "low_contrast", ImageEnhance.Contrast(image).enhance(rng.uniform(0.10, 0.28))
    yield "blur", image.filter(ImageFilter.GaussianBlur(rng.uniform(7, 12) if held_out else rng.uniform(6, 10)))
    tiny = int(rng.integers(12, 24) if held_out else rng.integers(10, 21))
    yield "pixelated", image.resize((tiny, tiny), RESAMPLE).resize(image.size, Image.Resampling.NEAREST)


def score_set(bundle, features, labels, positive):
    model = bundle["model"]
    classes = list(model.classes_)
    predictions = model.predict(features)
    probabilities = model.predict_proba(features)
    weights = bundle.get("concern_weight") or dict.fromkeys(positive, 1.0)
    concern = probabilities @ np.array([weights.get(label, 0) for label in classes])
    threshold = bundle.get("referral_threshold", bundle.get("threshold", 0.5))
    urgent = np.isin(labels, positive)
    return {
        "macro_f1": round(float(f1_score(labels, predictions, average="macro", zero_division=0)), 4),
        "review_recall": round(float((concern[urgent] >= threshold).mean()), 4),
        "nonreview_specificity": round(float((concern[~urgent] < threshold).mean()), 4),
        "images": len(labels),
    }


def compare_candidate(name, baseline, clinical, out):
    vectors, labels, partitions, kinds = zip(*clinical, strict=True)
    x = np.stack(vectors)
    classes = baseline["model"].classes_
    y = np.asarray(labels, dtype=classes.dtype)
    partition, kind = np.asarray(partitions), np.asarray(kinds)
    model = ExtraTreesClassifier(n_estimators=120, min_samples_leaf=3, class_weight="balanced",
                                 random_state=SEED, n_jobs=2)
    model.fit(x[partition == "train"], y[partition == "train"])
    positive = {
        "skin": baseline.get("referral_classes", ["mel", "bcc", "akiec"]),
        "chest_xray": ["pneumonia"], "dr": [0, 1], "oral": [0],
    }[name]
    validation = (partition == "validation") & (kind == "original")
    concern_weights = baseline.get("concern_weight") or dict.fromkeys(positive, 1.0)
    validated = model.predict_proba(x[validation]) @ np.array(
        [concern_weights.get(label, 0.0) for label in model.classes_],
    )
    val_positive = np.isin(y[validation], positive)
    # Pick a threshold using validation only. Preserve the baseline operating point.
    baseline_recall = score_set(baseline, x[validation], y[validation], positive)["review_recall"]
    target = max(baseline_recall, 0.95 if name == "chest_xray" else 0.90)
    threshold = float(np.quantile(validated[val_positive], 1 - target, method="lower"))
    candidate = {**baseline, "model": model, "referral_threshold": threshold,
                 "model_version": "synthetic-augmentation-candidate-v1"}
    results = {}
    for description, selection in (
        ("original_holdout", (partition == "test") & (kind == "original")),
        ("mild_variant_holdout", (partition == "test") & (kind != "original")),
    ):
        results[description] = {
            "baseline": score_set(baseline, x[selection], y[selection], positive),
            "candidate": score_set(candidate, x[selection], y[selection], positive),
        }
    joblib.dump(candidate, out / f"{name}_candidate.joblib", compress=3)
    return results


def train_quality(frame):
    """Fit the defect screen and choose a per-modality rejection threshold.

    An image is rejected on its total defect probability, 1 - P(original).
    The first version required one defect class alone to reach 0.96. With
    five defect types sharing the probability, a photograph blurred beyond
    use rarely put that much on a single class, and only about four in ten
    unusable images were caught. Scoring the defects together, with the
    threshold set just above the highest score of any clean validation
    image, caught 97% or more at the same false-rejection limit.
    """
    feature_cols = [key for key in frame if key.startswith("feature_")]
    train = frame[frame.partition.eq("train")]
    model = ExtraTreesClassifier(n_estimators=200, max_depth=18, min_samples_leaf=2,
                                 class_weight="balanced", random_state=SEED, n_jobs=1)
    model.fit(train[feature_cols].to_numpy(), train.label)
    original = list(model.classes_).index("original")
    thresholds, evaluation = {}, {}
    for purpose in MODALITIES:
        validation = frame[frame.partition.eq("validation") & frame.modality.eq(purpose)]
        clean = validation.label.eq("original").to_numpy()
        validation_defect = 1 - model.predict_proba(validation[feature_cols].to_numpy())[:, original]
        threshold = float(max(REJECT_FLOOR, validation_defect[clean].max(initial=0) + 0.00001))
        test = frame[frame.partition.eq("test") & frame.modality.eq(purpose)]
        test_defect = 1 - model.predict_proba(test[feature_cols].to_numpy())[:, original]
        normal = test.label.eq("original").to_numpy()
        flagged = test_defect >= threshold
        false_reject = float(np.mean(flagged[normal]))
        recall = float(np.mean(flagged[~normal]))
        deployable = false_reject <= 0.01 and recall >= 0.10
        if deployable:
            thresholds[purpose] = threshold
        evaluation[purpose] = {
            "clean_examples": int(normal.sum()), "defect_examples": int((~normal).sum()),
            "false_reject_rate": round(false_reject, 4), "defect_recall": round(recall, 4),
            "enabled": deployable,
        }
    return {"version": "sasthosetu-image-quality-v2", "model": model, "thresholds": thresholds,
            "score": "defect_probability"}, evaluation


def train_category_candidate(frame, output):
    # Purpose flags identify the selected upload field. Exclude them so the
    # category candidate can test whether the image itself supports a match.
    fields = [key for key in frame if key.startswith("feature_")][:-len(MODALITIES)]
    clear = frame[frame.label.eq("original")]
    train = clear[clear.partition.eq("train")]
    test = clear[clear.partition.eq("test")]
    candidate = ExtraTreesClassifier(n_estimators=100, max_depth=13, min_samples_leaf=4,
                                     class_weight="balanced", random_state=SEED, n_jobs=1)
    candidate.fit(train[fields].to_numpy(), train.modality)
    probabilities = candidate.predict_proba(test[fields].to_numpy())
    predicted = candidate.classes_[probabilities.argmax(axis=1)]
    joblib.dump({"model": candidate, "features": fields}, output / "image_category_candidate.joblib", compress=3)
    return {
        "heldout_examples": len(test), "macro_f1": round(float(f1_score(test.modality, predicted, average="macro")), 4),
        "confident_wrong": int(np.sum((predicted != test.modality.to_numpy()) & (probabilities.max(axis=1) >= 0.98))),
        "class_order": candidate.classes_.tolist(),
        "confusion_matrix": confusion_matrix(test.modality, predicted, labels=candidate.classes_).tolist(),
        "released": False,
    }


def retrain_quality_from_features():
    """Refit the quality screen from data/synthetic/imaging_acquisition.csv.gz.

    The feature table is committed, so the screen can be rebuilt without the
    15 GB of source images. The clinical candidate comparison in the report
    needs the images and is carried over unchanged.
    """
    frame = pd.read_csv(DERIVED)
    bundle, quality_metrics = train_quality(frame)
    joblib.dump(bundle, ARTIFACT, compress=3)
    path = ARTIFACT.with_name("synthetic_imaging_metrics.json")
    report = json.loads(path.read_text(encoding="utf-8"))
    report["quality"] = quality_metrics
    report["quality_rule"] = (
        "reject when 1 - P(original) exceeds every clean validation image and is at least "
        f"{REJECT_FLOOR}"
    )
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(quality_metrics, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-images", action="store_true", help="Save generated variants locally for inspection.")
    parser.add_argument("--from-features", action="store_true",
                        help="Retrain only the quality screen from the committed feature table, without images.")
    args = parser.parse_args()
    if args.from_features:
        retrain_quality_from_features()
        return
    output = ROOT / ".tmp" / "synthetic-imaging"
    output.mkdir(parents=True, exist_ok=True)
    quality = []
    candidates = {}
    for name, config in SCREENS.items():
        directory, _, purpose = config
        evaluated = []
        for row in sources(config, PARTITIONS):
            path = directory / row["file"]
            identity = hashlib.sha256(f"{name}|{row['file']}".encode()).hexdigest()[:18]
            rng = np.random.default_rng(SEED + int(identity[:8], 16))
            with Image.open(path) as decoded:
                image = ImageOps.exif_transpose(decoded).convert("RGB").resize((256, 256), RESAMPLE)
            for variant, augmented in variants(image, rng, held_out=row["partition"] != "train"):
                safe_variation = variant == "original" or variant.startswith("benign")
                vector = quality_vector(augmented, purpose)
                quality.append({
                    "source_id": identity, "modality": purpose, "partition": row["partition"],
                    "variant": variant, "label": "original" if safe_variation else variant,
                    **{f"feature_{index:02}": float(value) for index, value in enumerate(vector)},
                })
                if safe_variation:
                    evaluated.append((extract_features(augmented), row["label"], row["partition"], variant))
                if args.write_images and variant != "original":
                    folder = output / "images" / name / row["partition"] / variant
                    folder.mkdir(parents=True, exist_ok=True)
                    augmented.save(folder / f"{identity}.jpg", quality=95)
        print(f"{name}: trained features for {len(evaluated):,} clinical examples", flush=True)
        candidates[name] = compare_candidate(name, joblib.load(ART / f"{name}_model.joblib"), evaluated, output)
    frame = pd.DataFrame(quality)
    assert frame.groupby("source_id").partition.nunique().max() == 1
    DERIVED.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(DERIVED, index=False, encoding="utf-8", compression={"method": "gzip", "mtime": 0})
    bundle, quality_metrics = train_quality(frame)
    joblib.dump(bundle, ARTIFACT, compress=3)
    report = {
        "clinically_validated": False, "seed": SEED,
        "source_images": int(frame.source_id.nunique()), "total_examples": len(frame),
        "generated_variants": int(frame.variant.ne("original").sum()),
        "partition_rows": frame.partition.value_counts().to_dict(),
        "patient_grouping": "Uses each source's existing evaluation split; identifiers are not available for all sources.",
        "clinical_images_resized_to": 256,
        "quality": quality_metrics, "clinical_candidates": candidates,
        "category_candidate": train_category_candidate(frame, output),
    }
    ARTIFACT.with_name("synthetic_imaging_metrics.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8",
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
