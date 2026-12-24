"""A cautious decision rule for the triage classifier.

The most likely level is the wrong rule for a triage model: an urgent case
that looks a little like a GP visit is called a GP visit. Here a higher level
is chosen whenever its probability, together with the levels above it,
reaches that level's threshold. The thresholds are tuned on the validation
cases, never on the test cases, and are saved next to the model.
"""
from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence

# The levels a threshold may raise to. Raising self-care to a teleconsult
# costs little but would swamp the self-care level, so level 2 has none.
RAISABLE = (5, 4, 3)
GRID = (0.5, 0.4, 0.3, 0.25, 0.2, 0.15)
# Sending an urgent case to a lower level is the worse error: one under-rated
# case costs as much as four over-rated ones.
UNDER_TRIAGE_COST = 4


def cautious_level(probabilities: Sequence[float], classes: Sequence[int],
                   thresholds: Mapping[int, float]) -> int:
    """The highest level whose tail probability reaches its threshold.

    Never below the most likely level.
    """
    probabilities = list(probabilities)
    level = classes[max(range(len(probabilities)), key=probabilities.__getitem__)]
    for raise_to in sorted(thresholds, reverse=True):
        if raise_to <= level or raise_to not in classes:
            continue
        tail = sum(p for cls, p in zip(classes, probabilities, strict=True) if cls >= raise_to)
        if tail >= thresholds[raise_to]:
            return raise_to
    return level


def _scores(truth: Sequence[int], predicted: Sequence[int], classes: Sequence[int]) -> dict:
    f1s = []
    for cls in classes:
        tp = sum(t == cls and p == cls for t, p in zip(truth, predicted, strict=True))
        fp = sum(t != cls and p == cls for t, p in zip(truth, predicted, strict=True))
        fn = sum(t == cls and p != cls for t, p in zip(truth, predicted, strict=True))
        if tp + fp + fn and cls in truth:
            f1s.append(2 * tp / (2 * tp + fp + fn))
    return {
        "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else 0.0,
        "under_triage": sum(p < t for t, p in zip(truth, predicted, strict=True)),
        "over_triage": sum(p > t for t, p in zip(truth, predicted, strict=True)),
    }


def choose_thresholds(probabilities: Sequence[Sequence[float]], truth: Sequence[int],
                      classes: Sequence[int]) -> tuple[dict[int, float], dict]:
    """Thresholds with the lowest error cost, losing no accuracy.

    Among the settings whose macro-F1 is at least the most-likely-level rule's,
    take the lowest cost (an under-rated case costs ``UNDER_TRIAGE_COST``
    over-rated ones), then the fewest under-rated cases, then the highest
    thresholds (the least change from the plain rule).
    """
    truth = list(truth)
    plain = _scores(truth, [cautious_level(p, classes, {}) for p in probabilities], classes)
    best: tuple | None = None
    for values in itertools.product(GRID, repeat=len(RAISABLE)):
        thresholds = dict(zip(RAISABLE, values, strict=True))
        predicted = [cautious_level(p, classes, thresholds) for p in probabilities]
        score = _scores(truth, predicted, classes)
        if score["macro_f1"] < plain["macro_f1"]:
            continue
        cost = UNDER_TRIAGE_COST * score["under_triage"] + score["over_triage"]
        key = (cost, score["under_triage"], tuple(-v for v in values))
        if best is None or key < best[0]:
            best = (key, thresholds, score)
    if best is None:
        return {}, {**plain, "argmax_macro_f1": plain["macro_f1"],
                    "argmax_under_triage": plain["under_triage"]}
    _, thresholds, score = best
    return thresholds, {**score, "argmax_macro_f1": plain["macro_f1"],
                        "argmax_under_triage": plain["under_triage"]}
