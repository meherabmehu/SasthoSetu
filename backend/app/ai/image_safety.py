# -*- coding: utf-8 -*-
"""Pre-inference image quality checks for health photographs."""
from __future__ import annotations

import numpy as np
from PIL import Image
from .image_quality_model import classify_defect, quality_bundle, quality_vector


class ImageQualityError(ValueError):
    """An uploaded image is too poor to produce a meaningful screen."""

    def __init__(self, message, *, reason=None):
        super().__init__(message)
        self.reason = reason


RECAPTURE = {
    "dark": "The image is too dark. Use more even light and retake it.",
    "bright": "The image is too bright. Reduce glare or flash and retake it.",
    "low_contrast": "The image has too little contrast. Retake it so the area is clearly visible.",
    "blur": "The image is too blurry. Hold the camera steady and focus before retaking it.",
    "pixelated": "The image has too little detail. Upload the original image at a higher resolution.",
}

def validate_image_quality(
    image: Image.Image,
    *,
    purpose: str,
    min_mean: float = 12.0,
    max_mean: float = 242.0,
    min_std: float = 5.0,
    min_detail: float = 0.012,
) -> dict:
    """Reject clearly unusable, blank or uniform images before model inference."""
    rgb = np.asarray(image.convert("RGB").resize((128, 128), Image.Resampling.BILINEAR))
    gray = rgb.mean(axis=2)

    mean = float(gray.mean())
    std = float(gray.std())
    gradient_y, gradient_x = np.gradient(gray)
    detail = float(np.mean(np.hypot(gradient_x, gradient_y)))

    reasons: list[str] = []
    if mean < min_mean:
        reasons.append("image_is_too_dark")
    elif mean > max_mean:
        reasons.append("image_is_too_bright")
    if std < min_std:
        reasons.append("image_has_too_little_contrast")
    if detail < min_detail:
        reasons.append("image_is_too_blurry_or_uniform")

    defect = None
    if not reasons:
        bundle = quality_bundle()
        if purpose in bundle.get("thresholds", {}):
            defect = classify_defect(bundle, quality_vector(image, purpose), purpose)
            if defect:
                reasons.append(f"image_is_{defect}")

    result = {
        "accepted": not reasons,
        "reasons": reasons,
        "purpose": purpose,
        "brightness": round(mean, 2),
        "contrast": round(std, 2),
        "detail": round(detail, 4),
    }
    if reasons:
        primary = {
            "image_is_too_dark": "dark", "image_is_too_bright": "bright",
            "image_has_too_little_contrast": "low_contrast", "image_is_too_blurry_or_uniform": "blur",
        }.get(reasons[0], defect)
        raise ImageQualityError(RECAPTURE[primary], reason=primary)
    return result
