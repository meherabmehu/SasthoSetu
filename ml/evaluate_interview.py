"""Generate and score synthetic interview journeys. Writes no patient data."""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.ai.follow_up import VOICE_DANGER_SCREEN, next_questions  # noqa: E402
from app.ai.history_taking import SAFETY_PRIORITY  # noqa: E402
from app.modules.docs.evidence import CASES as SHOWCASE_CASES, case_trace  # noqa: E402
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
     "hx:skin:mucosa", "unknown", "ready"),
    ("cardiac_emergency", ("chest pain and difficulty breathing", "বুকে ব্যথা আর শ্বাস নিতে কষ্ট",
                          "buke betha ar shash nite koshto"),
     "", "", "emergency"),
)
# Every journey answers the whole doctor-style history the way a person
# would in each language: the scenario's own question as listed, any other
# yes/no "no", a choice "not sure", and age and duration as written below.
AGE_ANSWERS = ("30", "৩০", "30 bochor")
DURATION_ANSWERS = ("2 days", "২ দিন", "2 din")
MAX_TURNS = 24
# The questions follow the season's likely causes; score on one fixed date.
SCORED_ON = datetime(2026, 5, 15, tzinfo=timezone.utc)


def _answer(question: dict, index: int, expected_question: str, answer) -> str:
    if question["id"] == expected_question:
        return answer[index] if isinstance(answer, tuple) else answer
    if question["kind"] == "number":
        return AGE_ANSWERS[index] if question["id"] == "age" else "4"
    if question["kind"] == "duration":
        return DURATION_ANSWERS[index]
    if question["kind"] == "free_text":
        return "none"
    values = [option["value"] for option in question["options"]] or ["yes", "no", "unknown"]
    return "no" if "no" in values else "unknown"


def _journey(note: str, modality: str, index: int, expected_question: str, answer):
    answers: dict[str, str] = {}
    asked: list[str] = []
    safety: set[str] = set()
    state = next_questions(note, modality=modality, now=SCORED_ON)
    for _ in range(MAX_TURNS):
        if not state["questions"]:
            break
        question = state["questions"][0]
        if question["id"] in answers:
            break  # the same question again: a loop, reported as a mismatch
        asked.append(question["id"])
        if question["priority"] >= SAFETY_PRIORITY:
            safety.add(question["id"])
        answers[question["id"]] = _answer(question, index, expected_question, answer)
        state = next_questions(note, modality=modality, answers=answers, now=SCORED_ON)
    return asked, safety, answers, state


def evaluate() -> list[dict]:
    rows = []
    for case, notes, expected_question, answer, expected_status in SCENARIOS:
        for index, (language, note) in enumerate(zip(("en", "bn", "bl"), notes, strict=True)):
            for modality in CHANNELS:
                ids, safety, answers, final = _journey(note, modality, index, expected_question, answer)
                # A voice note is asked the danger signs first (speech can be
                # misheard); the scenario's own danger question comes next.
                heard = [key for key in ids if key != VOICE_DANGER_SCREEN.id]
                voice_first = modality != "voice" or not ids or ids[0] == VOICE_DANGER_SCREEN.id
                triage = triage_symptoms(TriageRequest(symptoms=note, answers=answers), use_llm=False)
                expected_emergency = expected_status == "emergency"
                rows.append({
                    "source": "synthetic_interview_regression", "case": case,
                    "language": language, "modality": modality, "note": note,
                    "answers": json.dumps(answers, ensure_ascii=False),
                    "expected_question": expected_question, "actual_questions": "|".join(ids),
                    "expected_status": expected_status, "actual_status": final["status"],
                    "triage_level": triage.triage_level.value,
                    "question_count": len(ids),
                    # A danger question must come first; any other scenario
                    # question must be asked at some point in the history.
                    "pass": voice_first and (
                        (heard[:1] == [expected_question] if expected_question in safety
                         or expected_question == "clarify_symptom" else expected_question in heard)
                        if expected_question else not ids
                    )
                    and len(ids) == len(set(ids))
                    and final["status"] == expected_status and not final["questions"]
                    and (triage.triage_level.value == "EMERGENCY") == expected_emergency
                    and (expected_status != "insufficient_information" or triage.low_confidence),
                })
    expected_levels = {
        "routine": "GP_VISIT",
        "follow-up-escalation": "EMERGENCY",
        "urgent": "EMERGENCY",
        "image": "TELECONSULT",
    }
    for case_id, spec in SHOWCASE_CASES.items():
        trace = case_trace(case_id)
        expected_level = expected_levels[case_id]
        expected_status = "emergency" if expected_level == "EMERGENCY" else "ready"
        rows.append({
            "source": "synthetic_showcase_regression", "case": case_id, "language": spec["language"],
            "modality": "image" if spec.get("image_kind") else "text", "note": spec["note"],
            "answers": json.dumps(spec["answers"], ensure_ascii=False),
            "expected_question": next(iter(spec["answers"]), ""), "actual_questions": "",
            "expected_status": expected_status,
            "actual_status": trace["status"],
            "triage_level": trace["final_urgency"], "question_count": len(trace["steps"]),
            "pass": len(trace["steps"]) == len(spec["answers"])
            and trace["status"] == expected_status
            and trace["final_urgency"] == expected_level
            and all(step["answer"] is not None for step in trace["steps"]),
        })
    return rows


def summarize(rows):
    groups = []
    for modality, language in sorted({(row["modality"], row["language"]) for row in rows}):
        subset = [row for row in rows if (row["modality"], row["language"]) == (modality, language)]
        expected_urgent = [row for row in subset if row["expected_status"] == "emergency"]
        groups.append({
            "modality": modality, "language": language, "cases": len(subset),
            "passed": sum(row["pass"] for row in subset),
            "median_questions": median(row["question_count"] for row in subset),
            "expected_emergencies": len(expected_urgent),
            "emergencies_missed": sum(row["triage_level"] != "EMERGENCY" for row in expected_urgent),
        })
    return {
        "scope": "Synthetic interview regression. Voice rows use transcripts; image rows exercise intake and questions.",
        "cases": len(rows), "passed": sum(row["pass"] for row in rows), "groups": groups,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, help="Write the measured aggregate evaluation as JSON.")
    args = parser.parse_args()
    os.environ["LLM_API_KEY"] = ""
    report = evaluate()
    output = ROOT / ".tmp" / "synthetic-interview-evaluation.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=report[0].keys())
        writer.writeheader()
        writer.writerows(report)
    failures = [row for row in report if not row["pass"]]
    if args.summary and not failures:
        args.summary.write_text(json.dumps(summarize(report), indent=2) + "\n", encoding="utf-8", newline="\n")
    for case, language in sorted({(row["case"], row["language"]) for row in failures}):
        print(f"Mismatch: {case} ({language})")
    print(f"Synthetic regression: {len(report) - len(failures)}/{len(report)} passed.")
    sys.exit(bool(failures))
