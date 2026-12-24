"""Screens trained on DINOv2 features get them at serving time, or step aside."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import joblib
import numpy as np
from PIL import Image
from sklearn.tree import DecisionTreeClassifier

from app.ai import image_embedding
from app.ai.artifact_loading import IncompatibleArtifact, load_artifact
from app.ai.image_embedding import DIMENSIONS, FEATURE_SET, ImageFeatures, preprocess
from app.ai.skin_features import FEATURE_NAMES

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml"))
import promote_imaging  # noqa: E402


def _photo(width=300, height=200):
    rng = np.random.default_rng(7)
    return Image.fromarray(rng.integers(0, 255, (height, width, 3), dtype=np.uint8))


def _tree(width):
    return DecisionTreeClassifier(max_depth=1, random_state=42).fit(
        np.array([[0] * width, [1] * width]), [0, 1])


class PreprocessTests(unittest.TestCase):
    def test_any_shape_becomes_one_normalised_square(self):
        for size in [(300, 200), (200, 300), (224, 224), (1000, 230)]:
            pixels = preprocess(_photo(*size))
            self.assertEqual((3, 224, 224), pixels.shape)
            self.assertEqual(np.float32, pixels.dtype)


class FeaturesForBundleTests(unittest.TestCase):
    def test_an_older_screen_gets_only_the_handcrafted_measurements(self):
        features = ImageFeatures(_photo())
        with patch.object(image_embedding, "embed", side_effect=AssertionError("not needed")):
            matrix = features.for_bundle({"model": None})
        self.assertEqual((1, len(FEATURE_NAMES)), matrix.shape)

    def test_the_embedding_is_measured_once_for_every_screen(self):
        features = ImageFeatures(_photo())
        fake = np.ones((1, DIMENSIONS), dtype=np.float32)
        with patch.object(image_embedding, "embed", return_value=fake) as embed:
            first = features.for_bundle({"feature_set": FEATURE_SET})
            second = features.for_bundle({"feature_set": FEATURE_SET})
        self.assertEqual(1, embed.call_count)
        self.assertEqual((1, len(FEATURE_NAMES) + DIMENSIONS), first.shape)
        np.testing.assert_array_equal(first, second)

    @unittest.skipUnless(image_embedding.available(), "embedding model not installed")
    def test_the_real_embedding_is_finite_and_repeatable(self):
        photo = _photo()
        first, second = image_embedding.embed([photo]), image_embedding.embed([photo])
        self.assertEqual((1, DIMENSIONS), first.shape)
        self.assertTrue(np.isfinite(first).all())
        np.testing.assert_allclose(first, second, rtol=1e-5, atol=1e-5)


class MissingEmbeddingTests(unittest.TestCase):
    def test_a_screen_that_needs_the_embedding_is_unavailable_without_it(self):
        class ScreenError(RuntimeError):
            pass

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "screen.joblib"
            joblib.dump({"model": _tree(4), "feature_set": FEATURE_SET}, path)
            with patch.object(image_embedding, "available", return_value=False):
                with self.assertRaisesRegex(ScreenError, "image embedding"):
                    load_artifact(path, ScreenError)
                with self.assertRaises(IncompatibleArtifact):
                    load_artifact(path)

    def test_an_older_screen_loads_without_the_embedding(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "screen.joblib"
            joblib.dump({"model": _tree(4)}, path)
            with patch.object(image_embedding, "available", return_value=False):
                self.assertIn("model", load_artifact(path))


class ServingWithoutTheEmbeddingTests(unittest.TestCase):
    """A chest film on a host without ONNX Runtime gets "unavailable", not a crash."""

    def test_the_chest_screen_reports_itself_unavailable(self):
        import io

        from app.ai import xray_service

        bundle = xray_service._ART / "chest_xray_model.joblib"
        if not bundle.exists() or joblib.load(bundle).get("feature_set") != FEATURE_SET:
            self.skipTest("the chest screen is not trained on DINOv2 features here")
        film = io.BytesIO()
        _photo(400, 400).convert("L").save(film, format="PNG")
        xray_service._bundle.cache_clear()
        try:
            with patch.object(image_embedding, "available", return_value=False):
                with self.assertRaises(xray_service.XrayModelError):
                    xray_service.assess_chest_xray(film.getvalue())
        finally:
            xray_service._bundle.cache_clear()


class PromotionTests(unittest.TestCase):
    def _candidate(self, root, model, feature_set):
        source, target = root / "candidate", root / "serving"
        source.mkdir()
        target.mkdir()
        bundle = {"model": model, "features": FEATURE_NAMES, "referral_threshold": 0.5}
        if feature_set:
            bundle["feature_set"] = feature_set
        joblib.dump(bundle, source / "pad_model.joblib")
        digest = hashlib.sha256((source / "pad_model.joblib").read_bytes()).hexdigest()
        (source / "pad_holdout.json").write_text(json.dumps(
            {"model_sha256": digest, "threshold": 0.5, "engineering_gate_passed": True}), encoding="utf-8")
        for suffix in ["metrics.json", "split.json", "evaluation.csv", "holdout_predictions.csv"]:
            (source / f"pad_{suffix}").write_text("record", encoding="utf-8")
        return source, target

    def test_a_combined_feature_screen_is_installed(self):
        with tempfile.TemporaryDirectory() as folder:
            source, target = self._candidate(
                Path(folder), _tree(len(FEATURE_NAMES) + DIMENSIONS), FEATURE_SET)
            with patch.object(image_embedding, "available", return_value=True):
                result = promote_imaging.promote(source, target, ["pad"])
            self.assertTrue(result["models"]["pad"]["promoted"])
            self.assertTrue((target / "pad_model.joblib").is_file())

    def test_a_screen_whose_width_disagrees_with_its_feature_set_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            source, target = self._candidate(Path(folder), _tree(len(FEATURE_NAMES)), FEATURE_SET)
            with patch.object(image_embedding, "available", return_value=True):
                with self.assertRaisesRegex(ValueError, "features differ"):
                    promote_imaging.promote(source, target, ["pad"])
            self.assertFalse((target / "pad_model.joblib").exists())

    def test_a_combined_feature_screen_is_refused_without_the_embedding(self):
        with tempfile.TemporaryDirectory() as folder:
            source, target = self._candidate(
                Path(folder), _tree(len(FEATURE_NAMES) + DIMENSIONS), FEATURE_SET)
            with patch.object(image_embedding, "available", return_value=False):
                with self.assertRaisesRegex(ValueError, "embedding"):
                    promote_imaging.promote(source, target, ["pad"])

    def test_promoting_some_screens_keeps_the_release_record_of_the_others(self):
        with tempfile.TemporaryDirectory() as folder:
            source, target = self._candidate(
                Path(folder), _tree(len(FEATURE_NAMES) + DIMENSIONS), FEATURE_SET)
            earlier = {"scope": "demo/research only", "clinically_validated": False, "models": {
                "oral": {"promoted": True, "candidate_sha256": "abc", "reason": "earlier release"}}}
            (target / "imaging_release.json").write_text(json.dumps(earlier), encoding="utf-8")
            with patch.object(image_embedding, "available", return_value=True):
                promote_imaging.promote(source, target, ["pad"])
            release = json.loads((target / "imaging_release.json").read_text(encoding="utf-8"))
            self.assertEqual(earlier["models"]["oral"], release["models"]["oral"])
            self.assertTrue(release["models"]["pad"]["promoted"])


if __name__ == "__main__":
    unittest.main()
