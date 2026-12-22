# -*- coding: utf-8 -*-
"""Learned ranking layers for the differential, with the safety rules in charge.

Two trained models serve here, and they answer different questions.

``condition_ranker``
    A model over the canonical symptom identifiers, trained on the same 41
    conditions the transparent differential knows about. It is fitted on
    symptom *sets*, not on free text, because the runtime already has the
    canonical identifiers and knows more of them than the note contained:
    answers to follow-up questions add symptoms afterwards.

``global_disease_ranker``
    A discovery model over a much broader set of 85 Bangla disease names.
    Those names are not the condition knowledge base's names, so their
    predictions are returned in a separate tier and never merged into the
    clinical differential. A patient reading "you may have X" next to a
    condition the safety layer has not reviewed would be misled.

How the learned layer is allowed to act
---------------------------------------
The learned ranker **blends** with the deterministic score; it does not
replace it. That is not a concession to sentiment, it is a clinical
requirement. The deterministic engine encodes things the training corpus
cannot know: that dengue is a monsoon disease in Bangladesh, that typhoid
presents with constipation, that a cardiac red flag outranks a routine
fever. The learned model was fitted on synthetic presentations generated
from the same knowledge base, so it has learned that knowledge back without
the seasonal and epidemiological reasoning attached. Letting it override
would quietly delete that reasoning from every result.

So the final ranking is:

    final = DETERMINISTIC_WEIGHT × deterministic_relative
          + MODEL_WEIGHT × calibrated_model_probability

with the deterministic score holding the majority share. The model can
break a tie the rules cannot, and it can surface a condition the rules
scored weakly but which genuinely fits the symptom set. It cannot overturn
the local epidemiology the rules encode.

The precedence rules are not negotiable:

1. **Red flags are never touched.** A condition the deterministic rules mark
   as a red flag keeps its time-critical position whatever the model believes.
2. **The model may only reorder among the deterministic candidates.** It can
   promote a condition the rules already found; it cannot introduce a
   clinical condition that the rules did not consider, because an unreviewed
   condition has no audited specialty, advice or acuity.
3. **Severity is never derived from a model.** The triage level comes from
   the rules, unchanged.

Every response that used one says so, and reports both the deterministic
likelihood and the model probability so a reader can see the two signals
separately rather than being handed one opaque number.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from .artifact_loading import IncompatibleArtifact, load_artifact

logger = logging.getLogger("sasthosetu.ai")

_ART = Path(__file__).resolve().parent / "artifacts"

CONDITION_RANKER_FILE = "condition_ranker.joblib"
GLOBAL_RANKER_FILE = "global_disease_ranker.joblib"

# The deterministic score keeps the majority share of the final ranking. The
# learned model is a strong second opinion, not the verdict.
DETERMINISTIC_WEIGHT = 0.65
MODEL_WEIGHT = 0.35

# Below this much model probability the learned layer did not materially
# contribute, so a reader is not shown a number that pretends to be evidence.
MODEL_SIGNIFICANCE_FLOOR = 0.05


class RankerUnavailable(RuntimeError):
    """The trained ranker is missing or was built with another library."""


@lru_cache(maxsize=1)
def _condition_ranker() -> dict | None:
    """The symptom-set condition ranker, or None when it is not built."""
    path = _ART / CONDITION_RANKER_FILE
    if not path.exists():
        return None
    try:
        return load_artifact(path, RankerUnavailable)
    except (RankerUnavailable, IncompatibleArtifact):
        logger.warning("Condition ranker artifact could not be loaded")
        return None


@lru_cache(maxsize=1)
def _global_ranker() -> dict | None:
    """The broad discovery ranker, or None when it is not built."""
    path = _ART / GLOBAL_RANKER_FILE
    if not path.exists():
        return None
    try:
        bundle = load_artifact(path, RankerUnavailable)
    except (RankerUnavailable, IncompatibleArtifact):
        logger.warning("Global discovery ranker artifact could not be loaded")
        return None
    if isinstance(bundle, dict):
        return bundle
    # An older bare pipeline. It can still predict, but it carries no
    # calibration, so it is served with a neutral temperature.
    return {
        "classifier": bundle,
        "binarizer": None,
        "temperature": 1.0,
        "classes": list(getattr(bundle, "classes_", [])),
        "model_version": "sasthosetu-global-ranker-v1.0",
    }


def _softmax(logits):
    import numpy as np

    shifted = logits - logits.max(axis=1, keepdims=True)
    exponentials = np.exp(shifted)
    return exponentials / exponentials.sum(axis=1, keepdims=True)


def condition_probabilities(symptoms: list[str]) -> dict[str, float] | None:
    """Calibrated probability for every condition, or None when unavailable."""
    bundle = _condition_ranker()
    if bundle is None or not symptoms:
        return None

    import numpy as np

    binarizer = bundle["binarizer"]
    classifier = bundle["classifier"]
    if binarizer is None:
        return None

    # Symptoms the model was never fitted on are dropped rather than handed
    # over: the vectoriser warns about them, and a warning on every request
    # trains the reader to ignore warnings.
    known = set(binarizer.classes_)
    usable = [symptom for symptom in symptoms if symptom in known]
    if not usable:
        return None

    try:
        vector = binarizer.transform([usable])
        logits = classifier.decision_function(vector)
    except (ValueError, KeyError):
        # A symptom set the model cannot score. The differential falls back to
        # the deterministic ranking.
        return None
    if logits.ndim == 1:
        logits = np.column_stack([-logits, logits])

    probabilities = _softmax(logits / float(bundle.get("temperature", 1.0)))
    classes = list(bundle.get("classes") or classifier.classes_)
    return {
        str(label): float(probability)
        for label, probability in zip(classes, probabilities[0], strict=True)
    }


def discovery_candidates(text: str, limit: int = 3) -> list[dict]:
    """Broad disease names the text resembles, for a separate discovery tier.

    These are research-grade possibilities from a synthetic corpus. They are
    returned with their probability and an explicit research label, and the
    caller keeps them out of the clinical differential.
    """
    bundle = _global_ranker()
    if bundle is None or not (text or "").strip():
        return []

    classifier = bundle.get("classifier")
    if classifier is None or not hasattr(classifier, "predict_proba"):
        return []

    # The bundle carries a temperature fitted on validation data. predict_proba
    # ignores it, which served the uncalibrated probabilities the temperature
    # exists to correct, so the logits are scaled here instead.
    temperature = float(bundle.get("temperature") or 1.0)
    try:
        if hasattr(classifier, "decision_function"):
            import numpy as np

            logits = np.atleast_2d(classifier.decision_function([text]))
            probabilities = _softmax(logits / temperature)[0]
        else:
            probabilities = classifier.predict_proba([text])[0]
    except (ValueError, KeyError):
        return []

    classes = list(bundle.get("classes") or getattr(classifier, "classes_", []))
    ranked = sorted(
        (
            {
                "label": str(label),
                "likelihood": round(float(probability), 4),
            }
            for label, probability in zip(classes, probabilities, strict=True)
        ),
        key=lambda item: -item["likelihood"],
    )
    return ranked[:limit]


def _blended_rank(
    candidates: list[dict], probabilities: dict[str, float]
) -> tuple[list[dict], dict]:
    """Blend the learned probabilities into the deterministic ranking."""
    scored = []
    for candidate in candidates:
        probability = probabilities.get(candidate["condition"], 0.0)
        relative = float(candidate.get("relative_to_top", 0.0))
        final = (
            DETERMINISTIC_WEIGHT * relative
            + MODEL_WEIGHT * probability
        )
        scored.append(
            {
                **candidate,
                # The deterministic share is kept so a reviewer can see what
                # the rules said before the model was consulted.
                "rule_likelihood": candidate.get("likelihood"),
                "model_probability": round(probability, 4),
                "rank_score": final,
            }
        )

    def sort_key(item: dict) -> tuple:
        # Red flags first, by acuity, exactly as the deterministic engine
        # ordered them. The model only decides the order within each tier.
        if item.get("is_red_flag"):
            return (0, item.get("acuity", 9), -item["rank_score"])
        return (1, -item["rank_score"])

    scored.sort(key=sort_key)

    # Renormalise the blended score so the reported likelihood agrees with
    # the reported order. A list that reads 0.4, 0.2, 0.3 top to bottom is
    # not a ranking, it is a decoration.
    top_score = scored[0]["rank_score"] if scored else 0.0
    total = sum(item["rank_score"] for item in scored) or 1.0
    for item in scored:
        item["likelihood"] = round(item["rank_score"] / total, 3)
        item["relative_to_top"] = round(
            item["rank_score"] / top_score if top_score else 0.0, 3
        )
        item.pop("rank_score", None)

    top_model = scored[0]["model_probability"] if scored else 0.0
    return scored, {
        "model_used": True,
        "model_probability_top": round(top_model, 4),
        "model_significant": top_model >= MODEL_SIGNIFICANCE_FLOOR,
        "blend_weights": {
            "deterministic": DETERMINISTIC_WEIGHT,
            "learned_model": MODEL_WEIGHT,
        },
    }


def _ordering_moved(
    before: list[dict], after: list[dict]
) -> bool:
    """Whether the learned layer actually changed the order.

    A model that confirms the rules' order has not contributed anything, and
    saying "the model ranked this" would overstate what happened. The check
    compares the sequence of conditions, not their scores, because the scores
    are renormalised and would differ even when nothing moved.
    """
    return (
        [item["condition"] for item in before]
        != [item["condition"] for item in after]
    )


def rank_conditions(
    candidates: list[dict],
    symptoms: list[str],
) -> tuple[list[dict], dict]:
    """Blend the learned ranker into the deterministic differential.

    Returns the reordered candidates and a provenance record describing what
    the learned layer contributed, so a clinician can see whether a ranking
    came from the auditable rules, from the model, or from both.
    """
    if not candidates:
        return candidates, {"model_used": False}

    probabilities = condition_probabilities(symptoms)
    if probabilities is None:
        return candidates, {
            "model_used": False,
            "reason": "ranker artifact unavailable or the symptom set could not be scored",
        }

    ordered, provenance = _blended_rank(candidates, probabilities)
    provenance["model_version"] = (_condition_ranker() or {}).get(
        "model_version", "sasthosetu-condition-ranker-v1.0",
    )
    provenance["model_reordered"] = _ordering_moved(candidates, ordered)
    return ordered, provenance


def discovery_tier(text: str) -> dict:
    """The broad discovery layer, labelled as research-grade."""
    candidates = discovery_candidates(text)
    return {
        "enabled": bool(candidates),
        "model_version": (_global_ranker() or {}).get(
            "model_version", "sasthosetu-global-ranker-v1.0"
        ),
        "clinically_validated": False,
        "data_basis": "synthetic_global_disease_corpus",
        "candidates": candidates,
        "note_en": (
            "Broader possibilities from a research corpus. These are not "
            "clinical conclusions and a clinician must confirm them."
        ),
        "note_bn": (
            "গবেষণা কর্পোরাস থেকে প্রস্তাবিত সম্ভাবনা। এগুলো ক্লিনিক্যাল "
            "নির্ণয় নয়, চিকিৎসককে নিশ্চিত করতে হবে।"
        ),
    }


def ranker_status() -> dict:
    """Which learned layers are actually servable right now."""
    condition = _condition_ranker()
    global_bundle = _global_ranker()
    return {
        "condition_ranker": {
            "available": condition is not None,
            "model_version": (condition or {}).get(
                "model_version", "sasthosetu-condition-ranker-v1.0"
            ),
            "role": "advisory_ranker",
            "safety_authority": "deterministic_red_flags_and_differential",
            "blend_weights": {
                "deterministic": DETERMINISTIC_WEIGHT,
                "learned_model": MODEL_WEIGHT,
            },
        },
        "global_disease_ranker": {
            "available": global_bundle is not None,
            "model_version": (global_bundle or {}).get(
                "model_version", "sasthosetu-global-ranker-v1.0"
            ),
            "role": "discovery_only",
            "clinically_validated": False,
        },
    }
