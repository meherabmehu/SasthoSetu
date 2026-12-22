"""Identify acquisition defects in photographs and scans."""
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from .artifact_loading import IncompatibleArtifact, load_artifact

ARTIFACT = Path(__file__).with_name("artifacts") / "image_quality_ranker.joblib"
MODALITIES = ("skin photograph", "chest X-ray", "fundus photograph", "mouth photograph")
RESAMPLE = Image.Resampling.BILINEAR


def quality_vector(image, purpose):
    gray = np.asarray(image.convert("L").resize((128, 128), RESAMPLE), dtype=np.float32)
    dy, dx = np.gradient(gray)
    gradient = np.hypot(dx, dy)
    center = gray[24:104, 24:104]
    laplace = (4 * gray[1:-1, 1:-1] - gray[:-2, 1:-1] - gray[2:, 1:-1]
               - gray[1:-1, :-2] - gray[1:-1, 2:])
    gradient_avg = float(gradient.mean())
    return np.asarray([
        gray.mean(), gray.std(), gradient_avg,
        *np.percentile(gray, (5, 25, 50, 75, 95)),
        center.mean(), center.std(), np.mean(gray < 16), np.mean(gray > 239),
        np.mean(np.abs(laplace)), np.percentile(np.abs(laplace), 90),
        np.percentile(gradient, 90), np.mean(gradient < 0.5),
        *[float(purpose == item) for item in MODALITIES],
    ], dtype=np.float32)


@lru_cache(maxsize=1)
def quality_bundle():
    try:
        return load_artifact(ARTIFACT) if ARTIFACT.is_file() else {}
    except (IncompatibleArtifact, OSError, ValueError, EOFError):
        return {}


def classify_defect(bundle, vector, purpose):
    model = bundle.get("model")
    reject_at = bundle.get("thresholds", {}).get(purpose)
    if model is None or reject_at is None:
        return None
    probabilities = model.predict_proba(vector.reshape(1, -1))[0]
    classes = [str(label) for label in model.classes_]
    if bundle.get("score") == "defect_probability" and "original" in classes:
        # The threshold applies to every defect together. The reported defect
        # is the most likely one, so the message names the right fault.
        original = classes.index("original")
        if 1.0 - float(probabilities[original]) < reject_at:
            return None
        defects = [(float(p), label) for p, label in zip(probabilities, classes, strict=True) if label != "original"]
        return max(defects)[1]
    index = int(probabilities.argmax())
    label = classes[index]
    if label != "original" and probabilities[index] >= reject_at:
        return label
    return None
