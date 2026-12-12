from unittest.mock import patch

import numpy as np
from PIL import Image

from app.ai.image_quality_model import MODALITIES, classify_defect, quality_vector
from app.ai.image_safety import ImageQualityError, validate_image_quality


def test_quality_model_is_advisory_below_the_modality_threshold():
    class QualityClassifier:
        classes_ = np.array(["dark", "original"])

        def predict_proba(self, _):
            return np.array([[0.97, 0.03]])

    purpose = MODALITIES[0]
    sample = Image.new("RGB", (256, 256), "black")
    vector = quality_vector(sample, purpose)
    bundle = {"model": QualityClassifier(), "thresholds": {purpose: 0.98}}
    assert classify_defect(bundle, vector, purpose) is None
    bundle["thresholds"][purpose] = 0.96
    assert classify_defect(bundle, vector, purpose) == "dark"
    assert classify_defect(bundle, vector, MODALITIES[1]) is None


def test_direct_quality_rules_return_actionable_defects_before_ml():
    for color, reason in (("black", "dark"), ("white", "bright"), ("gray", "low_contrast")):
        with patch("app.ai.image_safety.quality_bundle", side_effect=AssertionError("loaded quality model")):
            try:
                validate_image_quality(Image.new("RGB", (320, 320), color), purpose=MODALITIES[0])
            except ImageQualityError as error:
                assert error.reason == reason
            else:
                raise AssertionError(f"Accepted known unusable {color} image")
