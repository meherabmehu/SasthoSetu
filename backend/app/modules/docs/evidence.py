"""Reproducible showcase evidence. The examples contain no patient data."""

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

from app.ai.follow_up import next_questions
from app.modules.symptom_checker.service import triage_symptoms
from app.schemas.triage import TriageRequest

ARTIFACTS = Path(__file__).resolve().parents[2] / "ai" / "artifacts"
FEVER_AND_COUGH = "জ্বর ও কাশি"
# The interview follows the season's likely causes; the showcase uses one date.
SHOWCASE_DATE = datetime(2026, 5, 15, tzinfo=timezone.utc)

CASES = {
    "routine": {
        "title": "An interview that stops when it has enough context",
        "note": FEVER_AND_COUGH,
        "language": "bn",
        "answers": {
            "symptom:shortness_of_breath": "no", "age": "২৮", "duration": "২ দিন",
            "hx:cough:sputum": "dry", "symptom:runny_nose": "yes", "symptom:body_ache": "no",
        },
        "link": "/triage.html",
    },
    "follow-up-escalation": {
        "title": "Same symptoms, breathing difficulty reported in a follow-up",
        "note": FEVER_AND_COUGH,
        "language": "bn",
        "answers": {"symptom:shortness_of_breath": "yes"},
        "link": "/triage.html",
    },
    "urgent": {
        "title": "Reported warning signs bypass the interview",
        "note": "বুকে ব্যথা ও শ্বাস নিতে কষ্ট হচ্ছে",
        "language": "bn",
        "answers": {},
        "link": "/triage.html",
    },
    "image": {
        "title": "An image category and a separate symptom in one form",
        "note": "vomiting",
        "language": "en",
        "image_kind": "xray",
        "answers": {
            "symptom:shortness_of_breath": "no", "symptom:blood_vomiting": "no", "age": "34",
            "severity": "moderate", "symptom:diarrhea": "no", "symptom:heartburn": "no",
            "symptom:high_fever": "no",
        },
        "link": "/triage.html?image=xray",
    },
}


@lru_cache(maxsize=1)
def evaluation_card():
    try:
        metrics = json.loads((ARTIFACTS / "triage_metrics.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {
        "model": metrics["selected_model"],
        "test_size": metrics["test_size"],
        "macro_f1": metrics["test_macro_f1"],
        "emergency_recall": metrics["level5_recall"],
        "under_triage_count": metrics["under_triage_count"],
        "severe_band_errors": metrics["severe_band_errors"],
        "scope": "Offline held-out corpus with rule-derived urgency labels, primarily synthetic text.",
        "limitations": "Independent clinician-labelled Bangla evaluation and a prospective usability study are pending.",
    }


@lru_cache(maxsize=1)
def interview_report():
    try:
        return json.loads(Path(__file__).with_name("interview_evaluation.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@lru_cache(maxsize=1)
def synthetic_readiness_report():
    try:
        return json.loads(Path(__file__).with_name("synthetic_readiness_report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@lru_cache(maxsize=len(CASES))
def case_trace(case_id):
    case = CASES[case_id]
    note = case["note"]
    image = case.get("image_kind")
    context = {"modality": "image" if image else "text", "image_kind": image}
    answers = {}
    first = state = next_questions(note, now=SHOWCASE_DATE, **context)
    steps = []
    while state["questions"]:
        question = state["questions"][0]
        answer = case["answers"].get(question["id"])
        steps.append({
            "question": question["text_bn" if case["language"] == "bn" else "text_en"],
            "basis": question["question_basis"],
            "answer": answer,
        })
        if answer is None or question["id"] in answers:
            break
        answers[question["id"]] = answer
        state = next_questions(note, answers=answers, now=SHOWCASE_DATE, **context)
    baseline = triage_symptoms(TriageRequest(symptoms=note), use_llm=False)
    result = triage_symptoms(TriageRequest(symptoms=note, answers=answers), use_llm=False)
    return {
        "title": case["title"],
        "note": note,
        "link": case["link"],
        "image_category": image,
        "detected": first["symptoms_detected"],
        "steps": steps,
        "status": state["status"],
        "safety_flags": result.safety_flags,
        "baseline_urgency": baseline.triage_level.value,
        "final_urgency": result.triage_level.value,
        "handoff": result.recommended_specialty,
        "handoff_link": (
            "/hospitals.html" if result.triage_level.value == "EMERGENCY"
            else "/recommend.html?" + urlencode({"specialty": result.recommended_specialty})
        ),
        "evidence": result.evidence_sources,
        "scope": (
            "Synthetic image intake interview. The trace runs the written symptom assessment; "
            "use the product form to run image inference with a suitable sample."
            if image else "Synthetic example evaluated with the local symptom engine."
        ),
    }
