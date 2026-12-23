"""Score the synthetic doctor-style interview cases against the real engine.

Each case from ``generate_history_interview_dataset.py`` is run through
``next_questions`` one question at a time, answered from its profile
("unknown" for anything the profile does not cover), and then triaged with
``triage_symptoms(..., use_llm=False)``. Writes no patient data.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.ai.follow_up import next_question_page, next_questions  # noqa: E402
from app.ai.history_taking import MAX_HISTORY_QUESTIONS, SAFETY_PRIORITY  # noqa: E402
from app.modules.symptom_checker.service import triage_symptoms  # noqa: E402
from app.schemas.triage import TriageRequest  # noqa: E402
from generate_history_interview_dataset import OUTPUT as CASES_PATH  # noqa: E402

REPORT = ROOT / "backend" / "app" / "modules" / "docs" / "history_interview_evaluation.json"
RANK = {"SELF_CARE": 0, "TELECONSULT": 1, "GP_VISIT": 2, "SPECIALIST": 3, "EMERGENCY": 4}
MAX_TURNS = 30


def _neutral(question: dict) -> str:
    values = [option["value"] for option in question["options"]]
    return "no" if "no" in values else "unknown"


def _note_safety_questions(note: str) -> set[str]:
    """The danger questions the note alone calls for, before any history answer."""
    answers: dict[str, str] = {}
    for _ in range(MAX_TURNS):
        state = next_questions(note, answers=answers)
        if not state["questions"] or state["questions"][0]["priority"] < SAFETY_PRIORITY:
            break
        question = state["questions"][0]
        answers[question["id"]] = _neutral(question)
    return set(answers)


def _walk_pages(note: str, profile_answers: dict) -> tuple[int, dict]:
    """The web interview: answer each page with the profile's answers."""
    answers: dict[str, str] = {}
    pages = 0
    state = next_question_page(note)
    for _ in range(MAX_TURNS):
        fresh = [question for question in state["questions"] if question["id"] not in answers]
        if not fresh:
            break
        pages += 1
        for question in fresh:
            answers[question["id"]] = profile_answers.get(question["id"], "unknown")
        state = next_question_page(note, answers=answers)
    return pages, answers


def score_case(case: dict) -> dict:
    note = case["note"]
    profile_answers = case["answers_json"]
    if isinstance(profile_answers, str):
        profile_answers = json.loads(profile_answers)
    answers: dict[str, str] = {}
    asked: list[tuple[str, bool]] = []
    repeat = False
    state = next_questions(note)
    for _ in range(MAX_TURNS):
        if not state["questions"]:
            break
        question = state["questions"][0]
        if question["id"] in answers:
            repeat = True
            break
        asked.append((question["id"], question["priority"] >= SAFETY_PRIORITY))
        answers[question["id"]] = profile_answers.get(question["id"], "unknown")
        state = next_questions(note, answers=answers)
    else:
        repeat = True  # never finished
    ids = [key for key, _ in asked]
    first_routine = next((index for index, (_, safety) in enumerate(asked) if not safety), len(asked))
    early = _note_safety_questions(note)
    safety_first = all(ids.index(key) < first_routine for key in early if key in ids)
    expected = [key for key in case["expected_elements"].split("|") if key]
    baseline = triage_symptoms(TriageRequest(symptoms=note), use_llm=False).triage_level.value
    result = triage_symptoms(TriageRequest(symptoms=note, answers=answers), use_llm=False)
    final = result.triage_level.value
    findings = {finding["code"] for finding in result.history_findings}
    expected_finding = case.get("expected_finding", "")
    pages, page_answers = _walk_pages(note, profile_answers)
    grouped = triage_symptoms(TriageRequest(symptoms=note, answers=page_answers), use_llm=False)
    grouped_findings = {finding["code"] for finding in grouped.history_findings}
    return {
        "case_id": case["case_id"], "complaint": case["complaint"], "profile": case["profile"],
        "language": case["language"], "note": note, "asked": "|".join(ids),
        "non_safety_questions": sum(not safety for _, safety in asked),
        "cap_respected": sum(not safety for _, safety in asked) <= MAX_HISTORY_QUESTIONS,
        "repeat_free": not repeat and len(ids) == len(set(ids)),
        "safety_first": safety_first,
        "expected_elements": len(expected),
        "covered_elements": sum(key in ids for key in expected),
        "missing_elements": "|".join(key for key in expected if key not in ids),
        "baseline_level": baseline, "final_level": final,
        "never_lowered": RANK[final] >= RANK[baseline],
        "min_level_met": RANK[final] >= RANK[case["expected_min_level"]],
        "expect_emergency": bool(int(case["expect_emergency"])),
        "expected_finding": expected_finding,
        # An expected urgency floor must fire for its own reason, not just
        # land on the right level by another route.
        "finding_met": not expected_finding or expected_finding in findings,
        # The same case asked a page at a time, as the web page does.
        "pages": pages,
        "grouped_level": grouped.triage_level.value,
        "grouped_not_less_urgent": RANK[grouped.triage_level.value] >= RANK[final],
        "grouped_finding_met": not expected_finding or expected_finding in grouped_findings,
    }


def load_cases(path: Path = CASES_PATH) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _rate(rows: list[dict], key: str) -> float:
    return round(sum(bool(row[key]) for row in rows) / len(rows), 4) if rows else 1.0


def summarize(rows: list[dict]) -> dict:
    # Essential points are scored where the interview runs its course; a
    # red-flag answer ends it early by design.
    history_rows = [row for row in rows if row["profile"] != "red_flag" and row["expected_elements"]]
    per_complaint = defaultdict(lambda: [0, 0])
    for row in history_rows:
        per_complaint[row["complaint"]][0] += row["covered_elements"]
        per_complaint[row["complaint"]][1] += row["expected_elements"]
    for row in rows:
        if "+" not in row["complaint"]:
            per_complaint.setdefault(row["complaint"], [0, 0])
    covered = sum(value[0] for value in per_complaint.values())
    expected = sum(value[1] for value in per_complaint.values())
    emergencies = [row for row in rows if row["expect_emergency"]]
    benign = [row for row in rows if row["profile"] == "benign" and not row["expect_emergency"]
              and row["baseline_level"] != "EMERGENCY"]
    return {
        "scope": "synthetic",
        "description": (
            "Synthetic doctor-style interview cases: 15 complaint templates x Bangla, Banglish, English "
            "and mixed notes x child, adult and older patients x female and male x benign, worsening and "
            "red-flag answers. Scored against the reviewed rules, not against clinicians."
        ),
        "cases": len(rows),
        "merged_complaint_cases": sum("+" in row["complaint"] for row in rows),
        "cap": MAX_HISTORY_QUESTIONS,
        "essential_coverage": {
            "overall": round(covered / expected, 4) if expected else 1.0,
            "per_complaint": {
                name: round(value[0] / value[1], 4) if value[1] else None
                for name, value in sorted(per_complaint.items())
            },
        },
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
        "finding_met_rate": _rate(rows, "finding_met"),
        "median_non_safety_questions": sorted(row["non_safety_questions"] for row in rows)[len(rows) // 2],
        "median_pages": sorted(row["pages"] for row in rows)[len(rows) // 2],
        "max_pages": max(row["pages"] for row in rows),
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
