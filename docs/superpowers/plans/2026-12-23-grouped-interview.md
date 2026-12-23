# Grouped Interview Pages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ask the doctor-style interview on about 3 pages instead of 9 screens.

**Architecture:** `next_question_page()` wraps `next_questions()`, running it ahead with "unknown" answers to collect one stage's questions. A `grouped` request flag selects it. The web page renders a page of questions with one button.

**Tech Stack:** FastAPI, Pydantic v2, unittest, vanilla JS, Playwright smoke.

**Spec:** docs/superpowers/specs/2026-12-23-grouped-interview-design.md

## Global Constraints
- The safety rules, the order, MAX_HISTORY_QUESTIONS = 8 and the severity reservation are unchanged.
- Rural channels and calls without `grouped` keep one question per response.
- Copy: "None of these" / "এগুলোর কোনোটিই নয়"; "Next" / "পরের ধাপ"; "See my result" / "ফলাফল দেখুন"; "Step {n} of about {m}" / "ধাপ {n} / আনুমানিক {m}".
- Bump the service worker VERSION when the shell changes (v31 → v32).
- Run tests with `LLM_API_KEY=` empty. Commit as meherabmehu, no co-author line.

## Review Focus
- A page answered with real values that open new questions must yield a further page, not end.
- A "yes" on the danger page ends as an emergency with no further page.
- An invalid age on the basics page returns that page again with `invalid_answer_id`.
- The grouped final level is never below the one-at-a-time level (evaluator metric).
- An image interview's screening questions still come first.

---

### Task 1: Engine pages
**Files:** Modify `backend/app/ai/follow_up.py`. Test: `backend/tests/test_grouped_interview.py`.

**Interfaces:** Produces `next_question_page(note: str, **kwargs) -> dict`, with the same keys as `next_questions`. `questions` holds the page, and `progress` is `{"grouped": True, "pages_left": int, "cap": 8, "asked": int}`.

- [ ] Tests:
  - chest tightness: page 1 is `[symptom:shortness_of_breath, symptom:sweating]`; with both answered "no", page 2 is `[age, duration]`; then page 3 contains `severity` and `course`.
  - a "yes" to a danger question gives status `emergency` and no questions.
  - an invalid age gives `invalid_answer_id == "age"` and `age` on the page.
  - a fever "yes" during a urinary history opens a further page.
  - `pages_left` on page 1 equals the number of pages actually walked.
- [ ] Run (RED), implement, run (GREEN).

### Task 2: API flag
**Files:** `backend/app/schemas/follow_up.py` (`grouped: bool = False`, excluded from `question_arguments`); both follow-up routes. Test: an endpoint call with `grouped: true` returns more than one question for chest tightness; without it, exactly one.

### Task 3: Web page
**Files:** `frontend/triage.html`, `frontend/service-worker.js` (v32), `tools/browser_smoke.py` (finish_interview answers every row of a page).
- [ ] The smoke test walks a grouped interview to a result in ≤ 5 pages. The browser smoke passes.

### Task 4: Evaluation and docs
**Files:** `ml/evaluate_history_interview.py` (grouped walk; `median_pages`, `max_pages`, `grouped_not_less_urgent_rate`), the regenerated `backend/app/modules/docs/history_interview_evaluation.json`, `docs/adaptive_symptom_interview.md`, `README.md`. Test: `SyntheticEvaluationTests` asserts `grouped_not_less_urgent_rate == 1.0` and `max_pages <= 5`.
