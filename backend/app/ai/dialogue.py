"""Advisory dialogue ranking over confirmed symptom context."""
from functools import lru_cache
from pathlib import Path

from .artifact_loading import IncompatibleArtifact, load_artifact
from .lexicon import SYMPTOMS

ARTIFACT = Path(__file__).with_name("artifacts") / "dialogue_rankers.joblib"

FOCUS = {
    "breathing": {"cough", "shortness_of_breath", "wheezing", "sore_throat", "runny_nose"},
    "fever": {"fever", "high_fever", "body_ache", "chills", "eye_pain"},
    "digestion": {"abdominal_pain", "diarrhea", "vomiting", "nausea", "bloody_stool", "blood_vomiting"},
    "head": {"headache", "sudden_severe_headache", "dizziness", "stiff_neck", "slurred_speech"},
    "chest": {"chest_pain", "palpitations", "sweating"},
    "skin": {"itching", "skin_rash", "rash", "bruising"},
    "urinary": {"burning_urination", "frequent_urination", "blood_in_urine", "flank_pain"},
    "eyes": {"blurred_vision", "vision_loss", "red_eye", "eye_pain"},
    "movement": {"back_pain", "joint_pain", "muscle_ache", "joint_swelling"},
    "wellbeing": {"insomnia", "anxiety", "fatigue", "loss_of_appetite"},
    "oral": {"toothache", "mouth_ulcer", "bleeding_gums", "difficulty_swallowing"},
}


def focus_options(symptoms):
    return {key: sorted(group.intersection(symptoms)) for key, group in FOCUS.items()
            if group.intersection(symptoms)}


def dialogue_input(note, symptoms, absent, age, duration, answers):
    age_band = "unset" if age is None else "young" if age < 5 else "child" if age < 16 else "adult" if age < 65 else "older"
    time_band = "unset" if duration is None else "early" if duration < 3 else "recent" if duration < 14 else "persistent"
    state = [
        f"present_{key}" for key in sorted(symptoms)
    ] + [f"absent_{key}" for key in sorted(absent)]
    state.extend(f"answer_{key}_{value if value in {'yes', 'no', 'unknown'} else 'provided'}"
                 for key, value in sorted(answers.items()))
    return f"{note} age_{age_band} time_{time_band} " + " ".join(state)


@lru_cache(maxsize=1)
def _models():
    try:
        return load_artifact(ARTIFACT) if ARTIFACT.is_file() else {}
    except (IncompatibleArtifact, OSError, ValueError, EOFError):
        return {}


def scores(task, example, candidates):
    model = _models().get(task)
    if model is None:
        return {}
    probabilities = model.predict_proba([example])[0]
    return {label: float(value) for label, value in zip(model.classes_, probabilities, strict=True)
            if label in candidates}


def response_evidence(note, extracted, age, answers, emergency=False):
    """Select a concise explanation from confirmed facts, never a new finding."""
    symptoms = list(extracted.symptoms)
    options = focus_options(symptoms)
    if not symptoms:
        return {}
    learned = {}
    if len(options) > 1 and not emergency:
        learned = scores("answer", dialogue_input(
            note, symptoms, extracted.negated_symptoms, age, extracted.duration_days, answers,
        ), options)
    focus = max(options, key=lambda key: (learned.get(key, 0), len(options[key]))) if options else None
    priority = set(options.get(focus, ())) if not emergency else set()
    selected = sorted(symptoms, key=lambda item: item not in priority)[:3]
    return {
        "symptoms": selected,
        "labels_bn": [SYMPTOMS[key]["bn"][0] for key in selected],
        "labels_en": [SYMPTOMS[key]["en"][0] for key in selected],
        "duration_days": extracted.duration_days,
        "model_applied": bool(learned),
        "model_version": _models().get("version") if learned else None,
    }
