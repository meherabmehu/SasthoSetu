"""Generate and score synthetic interview journeys. Writes no patient data."""
from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.ai.follow_up import next_questions  # noqa: E402
from app.modules.symptom_checker.service import triage_symptoms  # noqa: E402
from app.schemas.triage import TriageRequest  # noqa: E402

CHANNELS = ("text", "voice", "form", "record")
SCENARIOS = (
    ("respiratory", ("fever and cough", "জ্বর ও কাশি", "jor ar kashi"),
     "symptom:shortness_of_breath", "no", "ready"),
    ("respiratory_warning", ("fever and cough", "জ্বর ও কাশি", "jor ar kashi"),
     "symptom:shortness_of_breath", "yes", "emergency"),
    ("fever_with_aches", ("high fever and body ache", "অনেক জ্বর ও শরীর ব্যথা", "onek jor ar shorir betha"),
     "dengue_warning_abdomen", "yes", "emergency"),
    ("unclear", ("not feeling right", "ভালো লাগছে না", "bhalo lagche na"),
     "clarify_symptom", "still unsure", "insufficient_information"),
    ("clarified", ("not feeling right", "ভালো লাগছে না", "bhalo lagche na"),
     "clarify_symptom", ("vomiting blood", "রক্ত বমি", "rokto bomi"), "emergency"),
    ("stool", ("diarrhea", "ডায়রিয়া", "diarrhea"),
     "symptom:bloody_stool", "unknown", "ready"),
    ("vomiting", ("vomiting", "বমি", "bomi"),
     "symptom:blood_vomiting", "yes", "emergency"),
    ("skin", ("itching", "চুলকানি", "chulkani"),
     "skin_change", "unknown", "ready"),
    ("cardiac_emergency", ("chest pain and difficulty breathing", "বুকে ব্যথা আর শ্বাস নিতে কষ্ট",
                          "buke betha ar shash nite koshto"),
     "", "", "emergency"),
)


def evaluate() -> list[dict]:
    rows = []
    for case, notes, expected_question, answer, expected_status in SCENARIOS:
        for index, (language, note) in enumerate(zip(("en", "bn", "bl"), notes, strict=True)):
            for modality in CHANNELS:
                first = next_questions(note, modality=modality)
                ids = [question["id"] for question in first["questions"]]
                answers = {}
                if expected_question:
                    answers[expected_question] = answer[index] if isinstance(answer, tuple) else answer
                final = next_questions(note, modality=modality, answers=answers)
                triage = triage_symptoms(TriageRequest(symptoms=note, answers=answers))
                expected_emergency = expected_status == "emergency"
                rows.append({
                    "source": "synthetic_interview_regression", "case": case,
                    "language": language, "modality": modality, "note": note,
                    "answers": json.dumps(answers, ensure_ascii=False),
                    "expected_question": expected_question, "actual_questions": "|".join(ids),
                    "expected_status": expected_status, "actual_status": final["status"],
                    "triage_level": triage.triage_level.value,
                    "pass": ids == ([expected_question] if expected_question else [])
                    and final["status"] == expected_status and not final["questions"]
                    and (triage.triage_level.value == "EMERGENCY") == expected_emergency
                    and (expected_status != "insufficient_information" or triage.low_confidence),
                })
    return rows


if __name__ == "__main__":
    os.environ["LLM_API_KEY"] = ""
    report = evaluate()
    output = ROOT / ".tmp" / "synthetic-interview-evaluation.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=report[0].keys())
        writer.writeheader()
        writer.writerows(report)
    failures = [row for row in report if not row["pass"]]
    for case, language in sorted({(row["case"], row["language"]) for row in failures}):
        print(f"Mismatch: {case} ({language})")
    print(f"Synthetic regression: {len(report) - len(failures)}/{len(report)} passed.")
    sys.exit(bool(failures))
