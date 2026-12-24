# -*- coding: utf-8 -*-
"""General-purpose image features from a pretrained vision model.

The 32 handcrafted measurements in ``skin_features`` say what a clinician
would look at, but they cannot see texture and structure the way a learned
model can: the rash screen cleared only 19% of healthy images. DINOv2-small
(Meta, Apache-2.0), run through ONNX Runtime on the CPU, turns a photograph
into 768 numbers (its summary token and the average of its patch tokens). A
screen trained on both sets keeps the explainable measurements and gains
what they miss.

The same function runs at training and at serving time. The model file is
``artifacts/image_embedding.onnx``; ``image_embedding.json`` records where it
came from, its licence and its SHA-256, which is checked before it is loaded.
"""
from __future__ import annotations

import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

_ART = Path(__file__).resolve().parent / "artifacts"
MODEL_FILE = _ART / "image_embedding.onnx"
MANIFEST_FILE = _ART / "image_embedding.json"
FEATURE_SET = "handcrafted+dinov2_small"
DIMENSIONS = 768

_SHORTEST_EDGE = 256
_CROP = 224
_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


class EmbeddingUnavailable(RuntimeError):
    """The embedding model or its runtime is missing or does not match."""


def available() -> bool:
    if not (MODEL_FILE.is_file() and MANIFEST_FILE.is_file()):
        return False
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


def preprocess(image: Image.Image) -> np.ndarray:
    """Resize the shortest edge to 256, centre-crop 224, normalise: (3, 224, 224)."""
    picture = image.convert("RGB")
    width, height = picture.size
    scale = _SHORTEST_EDGE / min(width, height)
    picture = picture.resize((max(_CROP, round(width * scale)), max(_CROP, round(height * scale))),
                             Image.BICUBIC)
    width, height = picture.size
    left, top = (width - _CROP) // 2, (height - _CROP) // 2
    picture = picture.crop((left, top, left + _CROP, top + _CROP))
    pixels = (np.asarray(picture, dtype=np.float32) / 255.0 - _MEAN) / _STD
    return pixels.transpose(2, 0, 1)


@lru_cache(maxsize=1)
def _session():
    if not available():
        raise EmbeddingUnavailable("The image embedding model or onnxruntime is not installed.")
    manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    digest = hashlib.sha256(MODEL_FILE.read_bytes()).hexdigest()
    if digest != manifest["sha256"]:
        raise EmbeddingUnavailable("The image embedding model does not match its recorded SHA-256.")
    import onnxruntime

    options = onnxruntime.SessionOptions()
    threads = int(os.environ.get("SASTHOSETU_EMBEDDING_THREADS", "0") or 0)
    if threads:
        options.intra_op_num_threads = threads
    return onnxruntime.InferenceSession(str(MODEL_FILE), options, providers=["CPUExecutionProvider"])


def embed(images: list[Image.Image]) -> np.ndarray:
    """(n, 768) features: the summary token and the mean of the patch tokens."""
    if not images:
        return np.zeros((0, DIMENSIONS), dtype=np.float32)
    batch = np.stack([preprocess(image) for image in images]).astype(np.float32)
    hidden = _session().run(None, {"pixel_values": batch})[0]
    return np.concatenate([hidden[:, 0, :], hidden[:, 1:, :].mean(axis=1)], axis=1).astype(np.float32)


class ImageFeatures:
    """One photograph's features, measured once for every screen that reads it.

    The handcrafted measurements are taken straight away; the DINOv2 features
    only when a screen trained on them asks, and then only once.
    """

    def __init__(self, image: Image.Image):
        from .skin_features import extract_features

        self._image = image.convert("RGB").copy()
        self.handcrafted = extract_features(self._image).reshape(1, -1)
        self._embedding: np.ndarray | None = None

    def for_bundle(self, bundle: dict) -> np.ndarray:
        if bundle.get("feature_set") != FEATURE_SET:
            return self.handcrafted
        if self._embedding is None:
            self._embedding = embed([self._image])
        return np.concatenate([self.handcrafted, self._embedding], axis=1)
