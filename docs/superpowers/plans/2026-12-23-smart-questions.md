# Smart Symptom Questions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Few questions chosen per patient (symptoms, age, temperature, answers), and a result that names the closest likely causes.

**Architecture:** The condition knowledge base gains age, duration and answer multipliers, and temperature becomes symptom evidence. `differential()` applies them and records reasons. After the danger and urgency checks, `next_questions` asks the question with the highest expected information gain over the candidates' chances. It stops when a cause is clearly ahead, when no question gains more than 0.05 bits, or after 5 smart questions. The triage response gains `likely_causes`.

**Tech Stack:** FastAPI, Pydantic v2, unittest, vanilla JS, Playwright smoke.

**Spec:** docs/superpowers/specs/2026-12-23-smart-questions-design.md

## Global Constraints
- Danger questions keep priority ≥ 112, come first and are never capped. Urgency is never lowered.
- At most `MAX_SMART_QUESTIONS = 5` non-danger questions.
- Stop when the top chance is ≥ 0.60 and at least 2 × the second, or the best gain is < 0.05 bits.
- Temperature: ≥ 38.0 °C adds fever; ≥ 39.5 °C adds high fever; < 37.5 °C denies fever unless the patient stated it.
- Age bands: child < 12, young 12–39, middle 40–59, older ≥ 60.
- `likely_causes`: at most 3, each with a chance ≥ 0.10, rounded to 0.05. Empty unless the top cause has ≥ 2 pieces of evidence.
- SMS, IVR and CHW (`history="safety"`) are unchanged.
- Run tests with `LLM_API_KEY=` empty. Commit as meherabmehu, with no co-author line. Service worker v32 → v33.

## Review Focus
- Temperature given: never ask about fever or measured temperature.
- Kidney infection, TB, coughing blood, pregnancy danger and child danger rules still fire (urgency checks).
- A note with no recognised symptom still gets the clarification question.
- Image interviews keep their screening question first.
- One everyday symptom with no other evidence shows no named cause.

---

### Task 1: Evidence and likely causes
**Files:** `backend/app/ai/conditions.py` (age, duration, answers fields), `backend/app/ai/differential.py` (`apply_temperature`, factors, reasons, `posterior`, `likely_causes`). Test: `backend/tests/test_smart_evidence.py`.
**Produces:**
- `apply_temperature(result, temperature_c)`.
- `differential(..., answers=None)`, using age.
- `condition_chances(symptoms, negated, *, age, duration_days, answers, now) -> list[dict]` (key, chance, reasons).
- `likely_causes(chances, evidence_count) -> list[dict]`.

### Task 2: Choosing questions
**Files:** `backend/app/ai/smart_questions.py` (`urgency_question`, `smart_question`, `MAX_SMART_QUESTIONS`), `backend/app/ai/follow_up.py` (full-mode selection; grouping only for danger questions). Tests: `backend/tests/test_smart_questions.py`, plus updates to the follow-up, history and grouped tests.

### Task 3: Triage response
**Files:** `backend/app/schemas/triage.py` (`likely_causes`), `backend/app/modules/symptom_checker/service.py` (temperature evidence, answers into the differential, `likely_causes`). Test: the service returns appendicitis first for the lower-right vignette.

### Task 4: Web page
**Files:** `frontend/triage.html` (tap to advance, "Question n of up to 5", likely-causes card), `frontend/service-worker.js`, `tools/browser_smoke.py`.

### Task 5: Proof and docs
**Files:** `ml/clinical_vignettes.py` (~150 hand-written vignettes), `ml/evaluate_smart_questions.py` → `backend/app/modules/docs/smart_question_evaluation.json`, the history evaluator's retired measures, `.github/workflows/ci.yml`, `docs/adaptive_symptom_interview.md`, `README.md`. Test: the report meets its targets (danger first and emergencies at 1.0, never lowered at 1.0, median smart questions ≤ 5, top-3 after questions > note only).
