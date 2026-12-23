"""Score the synthetic doctor-style interview cases against the real engine.

Each case from ``generate_history_interview_dataset.py`` is run through
``next_questions`` one question at a time, answered from its profile
("unknown" for anything the profile does not cover), and then triaged with
``triage_symptoms(..., use_llm=False)``. Writes no patient data.

The interview now chooses its questions from the answers (see
``evaluate_smart_questions.py`` for how well they find the cause). These cases
keep the safety measures: danger questions first, emergencies caught, urgency
floors reached for their own reason, never lowered, and the web page's path
never less urgent than one question at a time.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.ai.extraction import extract  # noqa: E402
from app.ai.follow_up import apply_interview_answers, next_question_page, next_questions  # noqa: E402
from app.ai.history_taking import SAFETY_PRIORITY, history_floor  # noqa: E402
from app.ai.smart_questions import MAX_SERIOUS_QUESTIONS, MAX_SMART_QUESTIONS  # noqa: E402
from app.modules.symptom_checker.service import triage_symptoms  # noqa: E402
from app.schemas.triage import TriageRequest  # noqa: E402
from generate_history_interview_dataset import OUTPUT as CASES_PATH  # noqa: E402

REPORT = ROOT / "backend" / "app" / "modules" / "docs" / "history_interview_evaluation.json"
RANK = {"SELF_CARE": 0, "TELECONSULT": 1, "GP_VISIT": 2, "SPECIALIST": 3, "EMERGENCY": 4}
MAX_TURNS = 30
# The likely causes follow the season; every case is scored on one fixed date.
SCORED_ON = datetime(2026, 5, 15, tzinfo=timezone.utc)


def _neutral(question: dict) -> str:
    values = [option["value"] for option in question["options"]]
    return "no" if "no" in values else "unknown"


def _note_safety_questions(note: str) -> set[str]:
    """The danger questions the note alone calls for, before any history answer."""
    answers: dict[str, str] = {}
    for _ in range(MAX_TURNS):
        state = next_questions(note, answers=answers, now=SCORED_ON)
        if not state["questions"] or state["questions"][0]["priority"] < SAFETY_PRIORITY:
            break
        question = state["questions"][0]
        answers[question["id"]] = _neutral(question)
    return set(answers)


def _walk_pages(note: str, profile_answers: dict) -> dict:
    """The web interview: answer each page with the profile's answers."""
    answers: dict[str, str] = {}
    state = next_question_page(note, now=SCORED_ON)
    for _ in range(MAX_TURNS):
        fresh = [question for question in state["questions"] if question["id"] not in answers]
        if not fresh:
            break
        for question in fresh:
            answers[question["id"]] = profile_answers.get(question["id"], "unknown")
        state = next_question_page(note, answers=answers, now=SCORED_ON)
    return answers


def _finding_matters(note: str, profile_answers: dict, finding: str, baseline: str) -> bool:
    """Whether the case's floor could change the outcome of the note alone.

    A floor matters when it raises the level or calls for in-person care
    today. "Severe" or "worse" in a case already at a doctor's visit changes
    nothing, so the interview no longer asks it there.
    """
    if not finding:
        return False
    entities = extract(note)
    apply_interview_answers(entities, profile_answers)
    floors = {f["code"]: f for f in history_floor(set(entities.symptoms), profile_answers, entities.duration_days)}
    floor = floors.get(finding)
    return floor is None or RANK[floor["level"]] > RANK[baseline] or floor["urgent_in_person"]


def score_case(case: dict) -> dict:
    note = case["note"]
    profile_answers = case["answers_json"]
    if isinstance(profile_answers, str):
        profile_answers = json.loads(profile_answers)
    answers: dict[str, str] = {}
    asked: list[tuple[str, bool]] = []
    finding_questions = 0
    repeat = False
    state = next_questions(note, now=SCORED_ON)
    careful = state["progress"].get("careful", False)
    for _ in range(MAX_TURNS):
        if not state["questions"]:
            break
        question = state["questions"][0]
        if question["id"] in answers:
            repeat = True
            break
        asked.append((question["id"], question["priority"] >= SAFETY_PRIORITY))
        finding_questions += question["priority"] < SAFETY_PRIORITY and not question["urgency_check"]
        answers[question["id"]] = profile_answers.get(question["id"], "unknown")
        state = next_questions(note, answers=answers, now=SCORED_ON)
        careful = careful or state["progress"].get("careful", False)
    else:
        repeat = True  # never finished
    ids = [key for key, _ in asked]
    first_routine = next((index for index, (_, safety) in enumerate(asked) if not safety), len(asked))
    early = _note_safety_questions(note)
    safety_first = all(ids.index(key) < first_routine for key in early if key in ids)
    baseline = triage_symptoms(TriageRequest(symptoms=note), use_llm=False).triage_level.value
    result = triage_symptoms(TriageRequest(symptoms=note, answers=answers), use_llm=False)
    final = result.triage_level.value
    findings = {finding["code"] for finding in result.history_findings}
    expected_finding = case.get("expected_finding", "")
    matters = _finding_matters(note, profile_answers, expected_finding, baseline)
    page_answers = _walk_pages(note, profile_answers)
    grouped = triage_symptoms(TriageRequest(symptoms=note, answers=page_answers), use_llm=False)
    grouped_findings = {finding["code"] for finding in grouped.history_findings}
    return {
        "case_id": case["case_id"], "complaint": case["complaint"], "profile": case["profile"],
        "language": case["language"], "note": note, "asked": "|".join(ids),
        "non_safety_questions": sum(not safety for _, safety in asked),
        # Urgency checks, which can raise the level, are never capped; the
        # questions that look for the cause stop at five, or at eight while
        # the answers point to a serious illness.
        "cause_questions": finding_questions,
        "cap_respected": finding_questions <= (MAX_SERIOUS_QUESTIONS if careful else MAX_SMART_QUESTIONS),
        "repeat_free": not repeat and len(ids) == len(set(ids)),
        "safety_first": safety_first,
        "baseline_level": baseline, "final_level": final,
        "never_lowered": RANK[final] >= RANK[baseline],
        "min_level_met": RANK[final] >= RANK[case["expected_min_level"]],
        "expect_emergency": bool(int(case["expect_emergency"])),
        "expected_finding": expected_finding,
        # An expected urgency floor that could change the outcome must fire
        # for its own reason, not just land on the right level another way.
        "finding_matters": matters,
        "finding_met": not matters or expected_finding in findings,
        # The same case asked as the web page does: danger checks on one page.
        "grouped_level": grouped.triage_level.value,
        "grouped_not_less_urgent": RANK[grouped.triage_level.value] >= RANK[final],
        "grouped_finding_met": not matters or expected_finding in grouped_findings,
    }


def load_cases(path: Path = CASES_PATH) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _rate(rows: list[dict], key: str) -> float:
    return round(sum(bool(row[key]) for row in rows) / len(rows), 4) if rows else 1.0


def summarize(rows: list[dict]) -> dict:
    emergencies = [row for row in rows if row["expect_emergency"]]
    benign = [row for row in rows if row["profile"] == "benign" and not row["expect_emergency"]
              and row["baseline_level"] != "EMERGENCY"]
    return {
        "scope": "synthetic",
        "description": (
            "Synthetic doctor-style interview cases: 15 complaint templates x Bangla, Banglish, English "
            "and mixed notes x child, adult and older patients x female and male x benign, worsening and "
            "red-flag answers. Scored against the reviewed rules, not against clinicians. The safety "
            "measures only: how well the questions find the cause is in smart_question_evaluation.json."
        ),
        "cases": len(rows),
        "merged_complaint_cases": sum("+" in row["complaint"] for row in rows),
        "cap": MAX_SMART_QUESTIONS,
        "serious_cap": MAX_SERIOUS_QUESTIONS,
        "safety_first_rate": _rate(rows, "safety_first"),
        "cap_respected_rate": _rate(rows, "cap_respected"),
        "repeat_free_rate": _rate(rows, "repeat_free"),
        "red_flag_emergency_rate": round(
            sum(row["final_level"] == "EMERGENCY" for row in emergencies) / len(emergencies), 4,
        ) if emergencies else 1.0,
        "benign_false_emergency_rate": round(
            sum(row["final_level"] == "EMERGENCY" for row in benign) / len(benign), 4,
        ) if benign else 0.0,
        "never_lowered_rate": _rate(rows, "never_lowered"),
        "min_level_met_rate": _rate(rows, "min_level_met"),
        "finding_cases_that_matter": sum(bool(row["finding_matters"]) for row in rows),
        "finding_met_rate": _rate(rows, "finding_met"),
        "median_non_safety_questions": sorted(row["non_safety_questions"] for row in rows)[len(rows) // 2],
        "max_non_safety_questions": max(row["non_safety_questions"] for row in rows),
        "grouped_not_less_urgent_rate": _rate(rows, "grouped_not_less_urgent"),
        "grouped_finding_met_rate": _rate(rows, "grouped_finding_met"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=CASES_PATH)
    parser.add_argument("--summary", type=Path, default=REPORT, help="Where to write the aggregate report.")
    parser.add_argument("--rows", type=Path, default=ROOT / ".tmp" / "history-interview-evaluation.csv")
    args = parser.parse_args()
    os.environ["LLM_API_KEY"] = ""
    rows = [score_case(case) for case in load_cases(args.cases)]
    args.rows.parent.mkdir(parents=True, exist_ok=True)
    with args.rows.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    report = summarize(rows)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in report.items() if key != "description"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
