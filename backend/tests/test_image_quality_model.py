from unittest.mock import patch

import numpy as np
from PIL import Image

from app.ai.image_quality_model import MODALITIES, classify_defect, quality_vector
from app.ai.image_safety import ImageQualityError, require_xray_film, validate_image_quality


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


def _film(tint=(1.0, 1.0, 1.0)):
    """A grey chest-film-like image under a coloured light."""
    y, x = np.mgrid[0:256, 0:256] / 256
    lungs = 0.15 + 0.7 * (
        np.exp(-((x - 0.3) ** 2 + (y - 0.5) ** 2) * 14)
        + np.exp(-((x - 0.7) ** 2 + (y - 0.5) ** 2) * 14)
    )
    pixels = np.stack([np.clip(lungs, 0, 1) * part for part in tint], axis=2)
    return Image.fromarray((pixels * 255).astype("uint8"))


def test_a_tinted_film_photographed_with_a_thumb_is_accepted():
    for tint in ((1.0, 1.0, 1.0), (0.72, 0.86, 1.0), (1.0, 0.88, 0.62)):
        film = _film(tint)
        film.paste((205, 150, 125), (0, 215, 45, 256))
        require_xray_film(film)


def test_a_colour_photograph_is_not_screened_as_a_chest_film():
    # Sky, grass and skin, each shaded from dark to light, so the same
    # brightness appears in several colours as it does outdoors.
    shade = np.linspace(0.35, 1.0, 256)[None, :, None]
    pixels = np.zeros((256, 256, 3))
    pixels[:110] = shade * np.array([0.35, 0.60, 1.00])
    pixels[110:190] = shade * np.array([0.30, 0.75, 0.25])
    pixels[190:] = shade * np.array([0.95, 0.65, 0.50])
    photo = Image.fromarray((pixels * 255).astype("uint8"))
    try:
        require_xray_film(photo)
    except ImageQualityError as error:
        assert error.reason == "not_xray"
    else:
        raise AssertionError("A colour photograph reached the chest X-ray model")


def load_tests(loader, tests, pattern):
    """Run the plain test functions too.

    CI runs `python -m unittest discover`, which only collects TestCase
    classes, so these functions were never executed there.
    """
    import inspect
    import unittest

    for name, function in sorted(globals().items()):
        if name.startswith("test_") and inspect.isfunction(function):
            tests.addTest(unittest.FunctionTestCase(function))
    return tests


def test_defect_probability_rule_rejects_on_all_defects_together():
    class QualityClassifier:
        classes_ = np.array(["blur", "dark", "original"])

        def predict_proba(self, _):
            # No single defect is confident, but together they outweigh a
            # clean photograph by far.
            return np.array([[0.45, 0.40, 0.15]])

    purpose = MODALITIES[0]
    vector = quality_vector(Image.new("RGB", (256, 256), "gray"), purpose)
    bundle = {"model": QualityClassifier(), "thresholds": {purpose: 0.8},
              "score": "defect_probability"}
    assert classify_defect(bundle, vector, purpose) == "blur"
    bundle["thresholds"][purpose] = 0.9
    assert classify_defect(bundle, vector, purpose) is None
