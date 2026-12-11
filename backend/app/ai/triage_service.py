# -*- coding: utf-8 -*-
"""BanglaMed-AI Triage Service.

End-to-end pipeline implementing POST /v1/triage from the platform document
(section 13.1):

    raw note (bn/en/banglish/mixed)
      -> entity extraction (symptoms, duration, qualifier, age)
      -> ML severity classification with calibrated confidence
      -> hard-coded red-flag safety override (never downgraded)
      -> care pathway + specialty recommendation + bilingual disclaimer

The model file is loaded once at import and reused across requests.
Every response carries a confidence score and a clinical disclaimer —
BanglaMed-AI is decision support, never autonomous care direction.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional

from .artifact_loading import load_artifact
import pandas as pd

from .extraction import extract
from .lexicon import CARE_PATHWAYS, SYMPTOMS, TRIAGE_LABELS
from .safety import apply_safety_override

_ART = Path(__file__).resolve().parent / "artifacts"

MODEL_VERSION = "banglamed-triage-v1.2"

DISCLAIMER = {
    "en": ("BanglaMed-AI is a decision-support tool, not a medical diagnosis. "
           "Always consult a registered physician. In an emergency go to the "
           "nearest hospital immediately."),
    "bn": ("বাংলামেড-এআই একটি সিদ্ধান্ত-সহায়ক টুল, চিকিৎসা নির্ণয় নয়। "
           "সবসময় রেজিস্টার্ড চিকিৎসকের পরামর্শ নিন। জরুরি অবস্থায় এখনই "
           "নিকটস্থ হাসপাতালে যান।"),
}


class ModelArtifactError(RuntimeError):
    """The trained model is missing or no longer matches the feature set."""


_REBUILD_HINT = (
    "Run 'python ml/prepare_all.py' from the project root to rebuild it."
)


@lru_cache(maxsize=1)
def _model():
    path = _ART / "triage_model.joblib"
    if not path.exists():
        raise ModelArtifactError(
            f"Triage model artifact is missing at {path}. {_REBUILD_HINT}"
        )
    return load_artifact(path, ModelArtifactError)


def _specialties(symptoms: list[str], flags: list[dict]) -> list[str]:
    if flags:
        return ["Emergency"]
    ranked = sorted(symptoms, key=lambda s: SYMPTOMS[s]["level"], reverse=True)
    seen: list[str] = []
    for s in ranked:
        sp = SYMPTOMS[s]["specialty"]
        if sp not in seen:
            seen.append(sp)
    return seen[:3] or ["General Medicine"]


def triage(notes: str, age: Optional[int] = None,
           language_hint: Optional[str] = None, *, answers=None, temperature_c=None) -> dict:
    """Run the full BanglaMed-AI triage pipeline on a free-text note."""
    from .follow_up import apply_interview_answers, interview_safety_flags

    ents = extract(notes or "")
    answers = answers or {}
    apply_interview_answers(ents, answers)
    eff_age = age if age is not None else ents.age

    model = _model()
    frame = pd.DataFrame([{"text": notes or "", "age": eff_age, "interview_entities": ents}])

    try:
        proba = model.predict_proba(frame)[0]
    except ValueError as exc:
        # The structured feature block is derived from the symptom lexicon, so
        # adding a symptom changes its width and a model trained before that
        # change can no longer score a request. Saying so plainly beats a
        # stack trace about StandardScaler.
        raise ModelArtifactError(
            "The triage model was trained against a different symptom "
            f"lexicon and can no longer score requests ({exc}). "
            + _REBUILD_HINT
        ) from exc
    classes = list(model.classes_)
    ml_level = int(classes[int(proba.argmax())])
    confidence = float(proba.max())

    flags = interview_safety_flags(ents, answers, eff_age, temperature_c)
    level = apply_safety_override(ml_level, flags)
    if flags:                      # rule override is deterministic, not probabilistic
        confidence = max(confidence, 0.98)
    elif not ents.symptoms:
        level = max(level, 2)
        confidence = 0.0

    confidence_percent = round(confidence * 100)
    if confidence_percent >= 85:
        confidence_band = "high"
    elif confidence_percent >= 60:
        confidence_band = "moderate"
    else:
        confidence_band = "low"
    low_confidence = confidence_percent < 60 or level != ml_level

    return {
        "severity_level": level,
        "severity_label": TRIAGE_LABELS[level],
        "ml_predicted_level": ml_level,
        "safety_override_applied": bool(flags) and level != ml_level,
        "recommended_pathway": CARE_PATHWAYS[level],
        "matched_specialties": _specialties(ents.symptoms, flags),
        "confidence_score": round(confidence, 3),
        "confidence": confidence_percent,
        "confidence_band": confidence_band,
        "low_confidence": low_confidence,
        "insufficient_information": not ents.symptoms and not flags,
        "uncertainty_note": (
            "The ML score is suggestive and is not a diagnosis. "
            "Safety red flags and clinician review remain authoritative."
            if not low_confidence
            else "The model result is uncertain or safety-overridden. "
                 "A clinician should review it."
        ),
        "uncertainty_note_bn": (
            "মডেলের স্কোর সম্ভাব্য নির্দেশনা, রোগ নির্ণয় নয়। "
            "নিরাপত্তা রেড ফ্ল্যাগ ও চিকিৎসকের পর্যালোচনা প্রাধান্য পায়।"
            if not low_confidence
            else "মডেলের ফল অনিশ্চিত বা নিরাপত্তা নিয়ম দ্বারা বদলানো হয়েছে। "
                 "চিকিৎসকের পর্যালোচনা প্রয়োজন।"
        ),
        "safety_flags": flags,
        "entities": ents.to_dict(),
        "level_probabilities": {int(c): round(float(p), 3)
                                for c, p in zip(classes, proba, strict=True)},
        "disclaimer": DISCLAIMER,
        "model_version": MODEL_VERSION,
    }


if __name__ == "__main__":
    for note in [
        "বুকে ব্যথা, শ্বাস নিতে কষ্ট, দুই দিন ধরে জ্বর",
        "amar 3 din dhore halka kashi r shordi",
        "হঠাৎ মুখ বেঁকে গেছে, কথা জড়িয়ে যাচ্ছে",
        "mild headache since yesterday",
    ]:
        r = triage(note)
        print(f"\n>> {note}\n   level={r['severity_level']} "
              f"({r['severity_label']}) conf={r['confidence_score']} "
              f"flags={[f['flag'] for f in r['safety_flags']]} "
              f"spec={r['matched_specialties']}")
