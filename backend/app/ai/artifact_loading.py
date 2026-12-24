"""Refuse incompatible pickles instead of silently serving unsupported models."""
import warnings
from threading import RLock

import joblib
from sklearn.exceptions import InconsistentVersionWarning


class IncompatibleArtifact(RuntimeError):
    pass

_LOAD_LOCK = RLock()


def load_artifact(path, error_type=IncompatibleArtifact, *, mmap_mode=None):
    try:
        with _LOAD_LOCK, warnings.catch_warnings():
            warnings.simplefilter("error", InconsistentVersionWarning)
            if mmap_mode is None:
                artifact = joblib.load(path)
            else:
                artifact = joblib.load(path, mmap_mode=mmap_mode)
    except InconsistentVersionWarning as error:
        raise error_type(
            f"{path.name} must be rebuilt with the installed scikit-learn version"
        ) from error
    _require_features(artifact, path, error_type)
    return artifact


def _require_features(artifact, path, error_type):
    """An image screen trained on DINOv2 features cannot run without them."""
    if not isinstance(artifact, dict) or "feature_set" not in artifact:
        return
    from . import image_embedding

    if artifact["feature_set"] != image_embedding.FEATURE_SET:
        raise error_type(f"{path.name} uses an unknown feature set {artifact['feature_set']!r}")
    if not image_embedding.available():
        raise error_type(f"{path.name} needs the image embedding model, which is not installed")
