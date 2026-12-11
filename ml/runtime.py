# -*- coding: utf-8 -*-
"""Shared runtime settings for the training and data preparation scripts."""
from __future__ import annotations

import os


def configure_worker_cpus() -> int:
    """Tell joblib how many cores it may use and return that number.

    joblib counts *physical* cores by shelling out to ``wmic`` on Windows.
    That tool was removed from recent Windows builds, so the call fails with
    ``[WinError 2]`` and joblib prints a multi-line traceback in the middle of
    every training run. The count it falls back to - logical cores - is the
    one we want anyway, so state it up front and keep the output readable.

    An existing LOKY_MAX_CPU_COUNT is respected so a machine can be limited
    from the outside.
    """
    existing = os.environ.get("LOKY_MAX_CPU_COUNT")
    if existing:
        try:
            return int(existing)
        except ValueError:
            pass

    cores = os.cpu_count() or 1
    os.environ["LOKY_MAX_CPU_COUNT"] = str(cores)
    return cores


def strip_stop_word_address(model):
    """Remove the memory address sklearn caches on its fitted vectorizers.

    scikit-learn records ``id(self.stop_words)`` so it can skip re-checking
    the stop-word list for consistency. That is a process memory address, so
    two runs that produce an identical model pickle to different bytes: the
    address lands in the artifact and changes on every rebuild.

    This matters here because the artifacts are committed and rebuilt in CI.
    A deployment that rebuilds the artifact and a developer who committed it
    would otherwise always see a diff, and the diff would be noise rather
    than a real change. Removing the attribute makes the artifact
    byte-reproducible.

    The attribute only guards a one-off warning, and sklearn's own test
    suite deletes it for the same reason. The model is unchanged: the
    vectorizer re-checks the stop-word list the first time it is used.
    """
    removed = 0

    def walk(obj, depth=0):
        nonlocal removed
        if depth > 12 or id(obj) in visited:
            return
        visited.add(id(obj))

        state = getattr(obj, "__dict__", None)
        if isinstance(state, dict) and "_stop_words_id" in state:
            del state["_stop_words_id"]
            removed += 1

        if isinstance(obj, dict):
            for value in list(obj.values()):
                walk(value, depth + 1)
        elif isinstance(obj, (list, tuple)):
            # A FeatureUnion holds (name, transformer) pairs, so the
            # vectorizer is reached through the tuple, not through a
            # dictionary.
            for item in obj:
                walk(item, depth + 1)
        elif isinstance(state, dict):
            for value in list(state.values()):
                walk(value, depth + 1)

    visited: set[int] = set()
    for calibrated in getattr(model, "calibrated_classifiers_", []):
        walk(calibrated.estimator)
    walk(getattr(model, "estimator", None))
    return removed
