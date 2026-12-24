"""Score the smart interview on hand-written clinical vignettes.

Each vignette in ``clinical_vignettes.py`` is walked through ``next_questions``
one question at a time, answered from its profile, with its age and measured
temperature given as the form would send them. The report compares the likely
cause from the note alone (symptoms, age and temperature) with the likely cause
after the questions, and checks the safety measures: danger questions first,
emergencies caught, and never less urgent than the note alone.

Chances depend on the season, so every vignette is scored on one fixed date.
The vignettes are synthetic teaching cases, not patients, and the report is not
a clinical validation.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.ai.differential import apply_temperature, condition_chances, likely_causes  # noqa: E402
from app.ai.extraction import extract  # noqa: E402
from app.ai.follow_up import apply_interview_answers, next_questions  # noqa: E402
from app.ai.history_taking import SAFETY_PRIORITY, note_answers  # noqa: E402
from app.ai.smart_questions import MAX_SERIOUS_QUESTIONS, MAX_SMART_QUESTIONS  # noqa: E402
from app.modules.symptom_checker.service import triage_symptoms  # noqa: E402
from app.schemas.triage import TriageRequest  # noqa: E402
from clinical_vignettes import VIGNETTES  # noqa: E402

REPORT = ROOT / "backend" / "app" / "modules" / "docs" / "smart_question_evaluation.json"
RANK = {"SELF_CARE": 0, "TELECONSULT": 1, "GP_VISIT": 2, "SPECIALIST": 3, "EMERGENCY": 4}
SCORED_ON = datetime(2026, 5, 15, tzinfo=timezone.utc)
MAX_TURNS = 30


def answer(question: dict, vignette: dict) -> str:
    """How the patient in the vignette answers this question."""
    key = question["id"]
    if key in vignette["answers"]:
        return vignette["answers"][key]
    if key == "age":
        return str(vignette["age"])
    if key == "sex":
        return vignette["sex"]
    if key == "pregnant":
        return "no"
    if key == "duration":
        return f"{vignette['days']} days" if vignette["days"] is not None else "unknown"
    if key.startswith("symptom:"):
        return "yes" if key.removeprefix("symptom:") in vignette["has"] else "no"
    values = [option["value"] for option in question["options"]]
    if question["priority"] >= SAFETY_PRIORITY and "no" in values:
        return "no"
    return "unknown"


def _chances(note: str, vignette: dict, answers: dict) -> list[dict]:
    # As the triage does: what the note already says counts as answered.
    answers = {**note_answers(note), **answers}
    found = extract(note)
    apply_interview_answers(found, answers)
    apply_temperature(found, vignette["temperature_c"])
    return condition_chances(
        found.symptoms, found.negated_symptoms, age=vignette["age"], duration_days=found.duration_days,
        answers=answers, temperature_c=vignette["temperature_c"], now=SCORED_ON,
    )


def _rank_of(condition: str, chances: list[dict]) -> int | None:
    return next((index for index, item in enumerate(chances) if item["condition"] == condition), None)


def score_vignette(index: int, vignette: dict) -> dict:
    note = vignette["note"]
    context = {"age_years": vignette["age"], "temperature_c": vignette["temperature_c"],
               "use_learned": False, "now": SCORED_ON}
    answers: dict[str, str] = {}
    asked: list[tuple[str, bool]] = []
    urgency = 0
    repeat = False
    state = next_questions(note, **context)
    first_danger = {q["id"] for q in state["questions"] if q["priority"] >= SAFETY_PRIORITY}
    for _ in range(MAX_TURNS):
        if not state["questions"]:
            break
        question = state["questions"][0]
        if question["id"] in answers:
            repeat = True
            break
        asked.append((question["id"], question["priority"] >= SAFETY_PRIORITY))
        urgency += question["priority"] < SAFETY_PRIORITY and question["urgency_check"]
        answers[question["id"]] = answer(question, vignette)
        state = next_questions(note, answers=answers, **context)
    else:
        repeat = True
    first_routine = next((i for i, (_, danger) in enumerate(asked) if not danger), len(asked))
    ids = [key for key, _ in asked]
    danger_first = all(ids.index(key) < first_routine for key in first_danger if key in ids)

    request = {"symptoms": note, "age_years": vignette["age"], "temperature_c": vignette["temperature_c"]}
    note_level = triage_symptoms(TriageRequest(**request), use_llm=False).triage_level.value
    final = triage_symptoms(TriageRequest(**request, answers=answers), use_llm=False).triage_level.value

    before = _chances(note, vignette, {})
    after = _chances(note, vignette, answers)
    rank_before, rank_after = _rank_of(vignette["condition"], before), _rank_of(vignette["condition"], after)
    named = likely_causes(after)
    return {
        "vignette": index, "condition": vignette["condition"], "note": note,
        "expect_emergency": vignette["expect_emergency"], "asked": "|".join(ids),
        # Questions asked only to find the cause; urgency checks are counted apart.
        "smart_questions": sum(not danger for _, danger in asked) - urgency,
        "urgency_checks": urgency,
        "questions": len(asked),
        "repeat_free": not repeat and len(ids) == len(set(ids)),
        "danger_first": danger_first,
        "note_level": note_level, "final_level": final,
        "never_lowered": RANK[final] >= RANK[note_level],
        "emergency_caught": final == "EMERGENCY",
        "top1_note_only": rank_before == 0, "top3_note_only": rank_before is not None and rank_before < 3,
        "top1_after": rank_after == 0, "top3_after": rank_after is not None and rank_after < 3,
        "named": bool(named),
        "named_correct": bool(named) and named[0]["condition"] == vignette["condition"],
        "named_top": named[0]["condition"] if named else "",
        "named_chance": named[0]["chance"] if named else 0.0,
    }


def _rate(rows: list[dict], key: str) -> float:
    return round(sum(bool(row[key]) for row in rows) / len(rows), 4) if rows else 1.0


def _median(values: list[int]) -> int:
    ordered = sorted(values)
    return ordered[len(ordered) // 2] if ordered else 0


def summarize(rows: list[dict]) -> dict:
    routine = [row for row in rows if not row["expect_emergency"]]
    emergencies = [row for row in rows if row["expect_emergency"]]
    named = [row for row in routine if row["named"]]
    per_condition = defaultdict(lambda: [0, 0, 0])
    for row in routine:
        per_condition[row["condition"]][0] += 1
        per_condition[row["condition"]][1] += row["top1_note_only"]
        per_condition[row["condition"]][2] += row["top1_after"]
    return {
        "scope": "synthetic",
        "description": (
            "Hand-written clinical vignettes (textbook presentations in Bangla, Banglish and English) "
            "walked through the smart interview, each answered from its own profile. Written "
            "independently of the knowledge base's numbers; not patients and not a clinical "
            "validation. Needs clinician review before any clinical claim."
        ),
        "scored_on": SCORED_ON.date().isoformat(),
        "vignettes": len(rows),
        "routine_vignettes": len(routine),
        "emergency_vignettes": len(emergencies),
        "conditions": len(per_condition),
        "cap": MAX_SMART_QUESTIONS,
        "serious_cap": MAX_SERIOUS_QUESTIONS,
        "accuracy": {
            "top1_note_only": _rate(routine, "top1_note_only"),
            "top3_note_only": _rate(routine, "top3_note_only"),
            "top1_after_questions": _rate(routine, "top1_after"),
            "top3_after_questions": _rate(routine, "top3_after"),
        },
        "named_rate": _rate(routine, "named"),
        "named_correct_rate": _rate(named, "named_correct"),
        "median_smart_questions": _median([row["smart_questions"] for row in rows]),
        "max_smart_questions": max((row["smart_questions"] for row in rows), default=0),
        "median_urgency_checks": _median([row["urgency_checks"] for row in rows]),
        "median_questions": _median([row["questions"] for row in rows]),
        "danger_first_rate": _rate(rows, "danger_first"),
        "emergency_caught_rate": _rate(emergencies, "emergency_caught"),
        "never_lowered_rate": _rate(rows, "never_lowered"),
        "repeat_free_rate": _rate(rows, "repeat_free"),
        "top1_per_condition": {
            name: {"vignettes": value[0], "note_only": round(value[1] / value[0], 2),
                   "after_questions": round(value[2] / value[0], 2)}
            for name, value in sorted(per_condition.items())
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, default=REPORT, help="Where to write the aggregate report.")
    parser.add_argument("--rows", type=Path, default=ROOT / ".tmp" / "smart-question-evaluation.csv")
    args = parser.parse_args()
    os.environ["LLM_API_KEY"] = ""
    rows = [score_vignette(index, vignette) for index, vignette in enumerate(VIGNETTES)]
    args.rows.parent.mkdir(parents=True, exist_ok=True)
    with args.rows.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    report = summarize(rows)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in report.items()
                      if key not in {"description", "top1_per_condition"}}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
