# Doctor-style Symptom Interview Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the 1–2 question follow-up with a structured, doctor-style history of up to 8 questions whose answers can escalate the triage result.

**Architecture:** A new data module `backend/app/ai/history_taking.py` holds core questions and 15 complaint templates plus pure functions that pick candidates, derive emergency flags and non-emergency floors from answers. `follow_up.next_questions()` merges these candidates with the existing safety and knowledge-base tiers and enforces the cap. `symptom_checker.service.triage_symptoms()` applies the floors and returns a structured `history` block. A synthetic case generator plus evaluator scores every template.

**Tech Stack:** Python 3.12, FastAPI/Pydantic, unittest (run via `python -m unittest`), vanilla JS frontend.

**Spec:** `docs/superpowers/specs/2026-12-23-doctor-style-interview-design.md`

## Global Constraints

- At most **8 non-safety questions** per interview; questions with priority ≥ **112** are safety questions and are exempt from the cap.
- One question per `next_questions()` response (existing contract).
- Answers may only **escalate** urgency or add facts; never lower it.
- Never ask what is already known: form age (`age_years`), age/duration in the note, symptoms already reported or denied, earlier answers.
- Sex asked only for templates marked sex-relevant; pregnancy only if female and age 12–50 (or age unknown).
- No LLM-generated questions. All wording bilingual (`text_en`, `text_bn`), Bangla short and plain.
- Commit as `git -c user.name=meherabmehu -c user.email=jamimmhj432@gmail.com commit ...`, no co-author trailer.
- Test command base (from `backend/`): `APP_ENV=test DATABASE_URL=sqlite:///:memory: SECRET_KEY=test-secret-key-at-least-32-characters-long ../.venv/Scripts/python.exe -X utf8 -m unittest <module>`.

## Review Focus

1. Age typed as Bangla digits or with a unit ("৩৫", "35 bochor") must parse; nonsense ("abc") must be re-asked with `invalid_answer_id="age"`, not crash. → Task 3 test `test_age_answer_parsing`.
2. Pregnancy stated in the note ("আমি গর্ভবতী", "ami pregnant", missed period) must not be asked again. → Task 3 test `test_pregnancy_in_note_is_not_asked`.
3. Form age and an `age` answer both present → form wins and no age question is asked. → Task 3 test `test_form_age_wins_and_skips_age_question`.
4. Male, child (<12) and older (>50) female patients never get the pregnancy question. → Task 2 test `test_pregnancy_only_for_women_of_childbearing_age`.
5. A late "yes" to a red-flag associated symptom after the cap still produces emergency. → Task 3 test `test_safety_survives_the_cap`.

---

### Task 1: Lexicon phrases and wrong generated mappings

**Files:**
- Modify: `backend/app/ai/lexicon_symptoms.py` (chest_pain, burning_urination entries)
- Modify: `backend/app/ai/generated_questions.py` (`CORPUS_SYMPTOM_MAP`)
- Test: `backend/tests/test_history_taking.py` (new, class `LexiconAndMappingTests`)

**Interfaces:** Produces lexicon surface forms used by Task 6 notes.

- [ ] **Step 1: Write failing tests**

```python
def test_common_chest_and_urine_wordings_are_understood(self):
    for text in ("bukay betha", "buker betha"):
        self.assertIn("chest_pain", extract(text).symptoms)
    for text in ("prosrabe jala", "প্রস্রাবে জ্বালা", "প্রস্রাবে জ্বালাপোড়া"):
        self.assertIn("burning_urination", extract(text).symptoms)

def test_generated_bank_does_not_map_unrelated_phrases(self):
    from app.ai.generated_questions import CORPUS_SYMPTOM_MAP
    for phrase in ("ফোকাস _করতে-অক্ষমতা", "হাটতে_অক্ষমতা", "নাড়ি_স্পন্দন কমা"):
        self.assertNotIn(phrase, CORPUS_SYMPTOM_MAP)
```

- [ ] **Step 2: Run, expect FAIL** — `... -m unittest tests.test_history_taking`
- [ ] **Step 3: Add the surface forms; delete the three mappings and any other entry in `CORPUS_SYMPTOM_MAP` whose phrase does not denote its symptom (audit by reading the table).**
- [ ] **Step 4: Run Task-1 tests, then `tests.test_artifact_reproducibility tests.test_extraction_robustness tests.test_generated_questions` (if present). If reproducibility fails because corpora labels changed, regenerate with `python ml/prepare_all.py --skip-download` and commit the regenerated artifacts in this task.**
- [ ] **Step 5: Commit** — "Understand common chest/urine wordings and drop wrong generated mappings"

### Task 2: History-taking data and candidate selection

**Files:**
- Create: `backend/app/ai/history_taking.py`
- Test: `backend/tests/test_history_taking.py` (class `TemplateSelectionTests`)

**Interfaces — Produces:**
- `HistoryQuestion` = existing `follow_up.Question` reused (import from `app.ai.follow_up` would be circular; define `Question` in a new tiny module `backend/app/ai/questions.py` and re-export from `follow_up` so existing imports keep working).
- `MAX_HISTORY_QUESTIONS = 8`; `SAFETY_PRIORITY = 112`.
- `CORE: dict[str, Question]` with ids `age` (kind `number`, priority 111), `sex` (single choice `female`/`male`/`other`, 109), `pregnant` (YES_NO, 108), `severity` (`mild`/`moderate`/`severe`, 89), `course` (`better`/`same`/`worse`, 88), `chronic_conditions` (`none`/`diabetes`/`high_bp`/`heart`/`lung`/`kidney`/`several`, 61), `medicines` (free text, 60). Existing `duration` stays in `follow_up` at priority raised to **110**.
- `TEMPLATES: dict[str, Template]` where `Template(complaint, triggers: frozenset[str], questions: tuple[Question, ...], sex_relevant: bool, essential: tuple[str, ...])`. Template question priorities descend from 100 in listed order. Associated-symptom questions use id `symptom:<lexicon id>` and YES_NO.
- `history_candidates(symptoms: set[str], known: set[str], answers: dict[str, str], age: int | None, sex: str | None, pregnant_known: bool) -> list[Question]` — applicable, unanswered core + template questions, templates ordered by max lexicon `level` of their triggers (desc) then name; deduplicated by id.
- `active_templates(symptoms: set[str]) -> list[Template]`.
- `REGISTRY: dict[str, Question]` — every core and template question by id (used for answer validation and the history block).

Template contents (ids → element; options in brackets; wording left to implementer):

| Template | Triggers | Questions (in order) | Sex-relevant |
|---|---|---|---|
| fever | fever, high_fever | `hx:fever:measured` [below_100, 100_102, above_102, not_measured]; `hx:fever:chills` YN; `hx:fever:pattern` [constant, comes_and_goes, night_only]; `symptom:body_ache` | no |
| headache | headache | `hx:headache:site` [one_side, both_sides, forehead, back_of_head]; `hx:headache:character` [throbbing, pressing, sharp]; `symptom:stiff_neck`; `symptom:blurred_vision`; `symptom:vomiting` | yes |
| chest_pain | chest_pain | `hx:chest:site` [centre, left, right, all_over]; `hx:chest:character` [pressure, sharp, burning]; `hx:chest:radiation` YN; `hx:chest:exertion` YN; `symptom:sweating` | no |
| abdominal_pain | abdominal_pain | `hx:abdomen:site` [upper, around_navel, lower_right, lower_left, lower_middle, all_over]; `hx:abdomen:pattern` [constant, comes_and_goes, cramping]; `symptom:vomiting`; `symptom:diarrhea` | yes |
| cough | cough | `hx:cough:sputum` [dry, phlegm, blood]; `symptom:fever`; `symptom:night_sweats`; `symptom:weight_loss` | no |
| breathing | shortness_of_breath | `hx:breath:onset` [sudden, gradual]; `hx:breath:exertion_only` YN; `symptom:chest_pain`; `symptom:swelling_legs` | no |
| gut | diarrhea, vomiting | `hx:gut:frequency` [under_3, 3_to_5, 6_plus]; `hx:gut:shared_food` YN; `symptom:abdominal_pain`; `symptom:fever` | no |
| urinary | burning_urination, frequent_urination, blood_in_urine | `symptom:burning_urination`; `symptom:frequent_urination`; `symptom:fever`; `hx:urine:flank` YN; `symptom:blood_in_urine` | yes |
| musculoskeletal | back_pain, joint_pain | `hx:msk:injury` YN; `hx:msk:radiation` YN; `symptom:swelling`; `hx:msk:night` YN; `hx:msk:numbness` YN | no |
| skin | rash, skin_rash, itching | `hx:skin:spreading` YN; `hx:skin:new_medicine` YN; `hx:skin:mucosa` YN; `symptom:fever` | no |
| dizziness | dizziness | `hx:dizzy:type` [spinning, light_headed, unsteady]; `hx:dizzy:fainted` YN; `symptom:palpitations`; `symptom:one_sided_numbness` | yes |
| sore_throat | sore_throat | `hx:throat:saliva` YN; `hx:throat:white_patches` YN; `symptom:fever`; `symptom:cough` | no |
| eye | eye_pain, blurred_vision | `hx:eye:red` YN; `hx:eye:injury` YN; `hx:eye:sudden_loss` YN; `symptom:headache` | no |
| fatigue | weakness, fatigue | `symptom:weight_loss`; `symptom:excessive_thirst`; `symptom:frequent_urination`; `hx:fatigue:blood_loss` YN; `symptom:low_mood` | yes |
| pregnancy | missed_period, pregnancy_bleeding, pregnancy_pain | `hx:preg:months` number; `hx:preg:movement` YN (reduced baby movement); `symptom:headache`; `symptom:blurred_vision`; `symptom:swelling_legs` | no |

`chronic_conditions` and `medicines` are candidates only when age ≥ 40, `pregnant=yes`, or a chest_pain / breathing / dizziness / fatigue template is active.

`essential` per template = its first three ids. A `symptom:` question whose symptom is a standalone red flag (`check_red_flags([s])` non-empty) gets priority 113 (safety tier) instead of its template slot.

- [ ] **Step 1: Write failing tests** (`TemplateSelectionTests`):
  - `test_every_template_is_bilingual_and_well_formed`: for every question in `REGISTRY`: non-empty `text_en`/`text_bn`; choice kinds have ≥2 options with `label_en`/`label_bn`; every `symptom:<id>` id is in `SYMPTOMS`; every template has 4–6 questions; 15 templates.
  - `test_back_pain_gets_its_own_history`: `[q.id for q in history_candidates({"back_pain"}, {"back_pain"}, {}, 40, None, False)][:3]` starts with `"hx:msk:injury"` after core basics (`age` absent since age known): assert `"hx:msk:injury" in ids and "symptom:joint_pain" not in ids`.
  - `test_known_facts_are_not_asked`: with `age=30`, answers `{"severity": "mild"}`, symptom `fever` known → `age`, `severity`, `symptom:fever` not in ids.
  - `test_pregnancy_only_for_women_of_childbearing_age` (Review Focus 4): abdominal pain; `sex="male", age=30` → no `pregnant`; `sex="female", age=8` → no; `sex="female", age=60` → no; `sex="female", age=28` → `pregnant` present; `sex="female", age=None` → present.
  - `test_sex_is_asked_only_when_relevant`: `{"cough"}` → no `sex`; `{"abdominal_pain"}` → `sex` present.
  - `test_context_questions_only_when_relevant`: `{"cough"}`, age 25 → no `chronic_conditions`; `{"chest_pain"}`, age 50 → `chronic_conditions` and `medicines` present.
  - `test_merged_templates_deduplicate`: `{"fever", "cough"}` → ids unique and `symptom:fever` absent (known).
- [ ] **Step 2: Run, expect FAIL (ImportError)**
- [ ] **Step 3: Create `questions.py` (move `Question`, `YES_NO`), re-export in `follow_up.py`; implement `history_taking.py`.**
- [ ] **Step 4: Run `tests.test_history_taking tests.test_follow_up` → PASS (follow_up unchanged behaviour so far).**
- [ ] **Step 5: Commit** — "Add doctor-style history templates for 15 common complaints"

### Task 3: Merge history into the interview with the cap

**Files:**
- Modify: `backend/app/ai/follow_up.py` (`next_questions`, `apply_interview_answers`, answer validation, `duration` priority 110)
- Modify: `backend/tests/test_follow_up.py` (update tests pinning old short sequences; keep all invariants)
- Test: `backend/tests/test_history_taking.py` (class `InterviewFlowTests`)

**Interfaces:**
- Consumes: Task 2 `history_candidates`, `REGISTRY`, `CORE`, `MAX_HISTORY_QUESTIONS`, `SAFETY_PRIORITY`, `active_templates`.
- Produces: `parse_age(answer: str) -> int | None` (in `history_taking.py`; accepts Bangla/ASCII digits, optional unit words, range 0–120); `interview_age(age_years, extracted, answers) -> int | None` (form > note > answer); `next_questions()` response adds `"progress": {"asked": int, "cap": 8}` where `asked` = answered non-safety questions + (1 if a non-safety question is returned else 0); `invalid_answer_id` may be `"age"`.

Rules for `next_questions()`:
- Validate every answer whose id is in `REGISTRY` with options: drop values not in its option set. Invalid `age` → drop, `invalid_answer_id="age"`.
- Candidates = existing safety/presentation bank ∪ `history_candidates(...)` (only when `can_ask` and symptoms present).
- Non-safety answered count ≥ 8 → drop all candidates with priority < 112.
- When any template is active, call `_knowledge_question(..., safety_only=True)` (fixes knee-pain-for-back-pain).
- Pregnancy known if `missed_period`/`pregnancy_bleeding`/`pregnancy_pain` extracted or note matches pregnant wording (`গর্ভবতী`, `pregnant`, `pet e baccha`); then `pregnant` is not asked.
- Remove the `_COMMON_COLD` early return so colds get the fever/cough templates.

- [ ] **Step 1: Write failing tests** (`InterviewFlowTests`), each driving `next_questions` in a loop answering `"no"` / first option / `"30"` / `"3 days"`:
  - `test_full_interview_is_capped_at_eight`: for every template trigger alone, count non-safety questions asked ≤ 8 and ≥ 5 (age unknown).
  - `test_safety_questions_come_first`: for `"jor ar matha betha"` the first question id is `dengue_warning_abdomen` or `headache_rapid_onset` (priority ≥ 112).
  - `test_age_answer_parsing` (RF 1): `parse_age("৩৫") == 35`, `parse_age("35 bochor") == 35`, `parse_age("abc") is None`, `parse_age("200") is None`; `next_questions("pet betha", answers={"age": "abc"})["invalid_answer_id"] == "age"`.
  - `test_pregnancy_in_note_is_not_asked` (RF 2): `"আমি গর্ভবতী, পেটে ব্যথা"` with `{"sex": "female", "age": "25"}` never yields `pregnant`.
  - `test_form_age_wins_and_skips_age_question` (RF 3): `age_years=40`, answers `{"age": "20"}` → `interview_age(...) == 40` and no `age` question asked.
  - `test_safety_survives_the_cap` (RF 5): answer 8 non-safety questions for `"matha betha ar jor"`, then add `{"symptom:stiff_neck": "yes"}` → `status == "emergency"`.
  - `test_back_pain_never_asks_knee_pain`: full `"komor betha"` journey never asks `symptom:joint_pain`.
  - `test_progress_counts_questions`: first response `progress == {"asked": 1, "cap": 8}` for `"kashi"` once safety question answered.
- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement the rules above.**
- [ ] **Step 4: Run `tests.test_history_taking`, then `tests.test_follow_up tests.test_emergency_events tests.test_patient_triage_result tests.test_dialogue tests.test_ai_endpoint_contracts`. Update only tests that pin the old short sequence (e.g. `test_common_duration_answers_finish_the_interview`, `test_known_patterns_can_finish_with_no_question`, `test_simple_fever_and_cough_check_breathing_then_missing_duration_across_modalities`) so they assert the new order/cap; keep every invariant test (incl. `test_interview_invariants_for_every_condition_in_the_knowledge_base`, raising its loop bound to 16).**
- [ ] **Step 5: Commit** — "Ask a full doctor-style history of up to eight questions"

### Task 4: Answers that escalate, and the history block

**Files:**
- Modify: `backend/app/ai/history_taking.py` (add flag/floor functions)
- Modify: `backend/app/ai/follow_up.py` (`interview_safety_flags` appends `history_flags`)
- Modify: `backend/app/modules/symptom_checker/service.py` (rename body to `_triage_symptoms`; `triage_symptoms` wraps it)
- Modify: `backend/app/schemas/triage.py` (`TriageResponse.history: list[dict] = []`, `history_findings: list[dict] = []`)
- Test: `backend/tests/test_history_taking.py` (class `EscalationTests`)

**Interfaces — Produces:**
- `history_flags(symptoms: set[str], answers: dict[str, str], age: int | None) -> list[dict]` — dicts `{"flag", "en", "bn"}` like existing flags. Flags: `cardiac_chest_pain` (chest_pain ∧ `hx:chest:character=pressure` ∧ (`hx:chest:radiation=yes` ∨ `symptom:sweating=yes` ∨ sweating extracted)); `meningitis_signs` (headache ∧ stiff_neck ∧ fever/high_fever); `pregnancy_danger` (pregnant=yes or missed_period, ∧ (abdominal_pain ∨ pregnancy_bleeding ∨ pregnancy_pain ∨ blurred_vision ∨ (headache ∧ severity=severe) ∨ `hx:preg:movement=yes`)); `back_pain_neuro_deficit` (`hx:msk:numbness=yes`); `sudden_vision_loss` (`hx:eye:sudden_loss=yes`).
- `history_floor(symptoms: set[str], answers: dict[str, str], duration_days: int | None) -> list[dict]` — dicts `{"code", "level", "urgent_in_person", "en", "bn"}`, level a `TriageLevel` value: `kidney_infection_signs` (burning/frequent urination ∧ fever ∧ `hx:urine:flank=yes` → GP_VISIT, urgent); `tb_screen` (cough ∧ (duration ≥ 14 ∨ weight_loss ∨ night_sweats) → GP_VISIT, note recommends a free TB test at a government DOTS centre); `coughing_blood` (`hx:cough:sputum=blood` → GP_VISIT, urgent); `severe_or_worsening` (severity=severe ∨ course=worse → GP_VISIT); `eye_injury` (`hx:eye:injury=yes` → SPECIALIST, urgent); `cannot_swallow_saliva` (`hx:throat:saliva=yes` → GP_VISIT, urgent); `skin_mucosa` (`hx:skin:mucosa=yes` → SPECIALIST, urgent).
- `history_summary(answers: dict[str, str]) -> list[dict]` — for answered ids in `REGISTRY` (plus `duration`): `{"id", "question_en", "question_bn", "answer", "answer_en", "answer_bn"}` in interview order.
- `triage_symptoms(request, *, use_llm=True)`: `response = _triage_symptoms(...)`; then for each floor whose level ranks above `response.triage_level` (via `SEVERITY_PRIORITY`) raise it, set `needs_doctor`, clear self-care notes, OR `urgent_in_person`, append the floor sentence to `advice`/`advice_bn`; always set `history` and `history_findings` (all floors that matched). Never lower a level.

- [ ] **Step 1: Write failing tests** (`EscalationTests`, using `triage_symptoms(TriageRequest(...), use_llm=False)`):
  - `test_pressure_chest_pain_spreading_to_arm_is_emergency`: symptoms `"buke betha"`, answers `{"hx:chest:character": "pressure", "hx:chest:radiation": "yes"}` → `EMERGENCY`, `"cardiac_chest_pain" in safety_flags`.
  - `test_sharp_chest_pain_without_spread_is_not_escalated_by_history`: `{"hx:chest:character": "sharp", "hx:chest:radiation": "no"}` → `"cardiac_chest_pain" not in safety_flags`.
  - `test_kidney_infection_pattern_is_urgent`: `"prosrabe jala ar jor"`, `{"hx:urine:flank": "yes"}` → level ≥ GP_VISIT and `urgent_in_person`.
  - `test_long_cough_recommends_tb_test`: `"kashi"`, `{"duration": "20 days"}` → `"tb_screen"` in `[f["code"] for f in history_findings]`, level ≥ GP_VISIT.
  - `test_pregnant_with_abdominal_pain_is_emergency`: `"pet betha"`, `{"sex": "female", "age": "26", "pregnant": "yes"}` → `EMERGENCY`.
  - `test_answers_never_lower_urgency`: for 10 notes, the level with benign answers (`severity=mild`, `course=better`, all YN `no`) ranks ≥ the level with no answers.
  - `test_history_block_lists_answers_bilingually`: `{"severity": "severe"}` → `history[0]["answer_bn"]` non-empty and level ≥ GP_VISIT.
- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `tests.test_history_taking tests.test_triage tests.test_patient_triage_result tests.test_ai_endpoint_contracts tests.test_follow_up` → PASS.**
- [ ] **Step 5: Commit** — "Let interview answers raise urgency and return a structured history"

### Task 5: Progress line and age error in the interview screen

**Files:**
- Modify: `frontend/triage.html` (`renderFollowUps`)
- Modify: `frontend/js/i18n*.js` if strings live there (else inline `bn ? … : …` like neighbours)
- Modify: `frontend/service-worker.js` (bump `VERSION`, triage.html is precached)

**Interfaces:** Consumes `progress` and `invalid_answer_id` from Task 3.

- [ ] **Step 1:** Render `প্রশ্ন {asked} / সর্বোচ্চ {cap}` or `Question {asked} of up to {cap}` above the question when `payload.progress?.asked` is truthy; show "সঠিক বয়স লিখুন, যেমন ৩৫।" / "Enter a valid age, such as 35." when `invalid_answer_id === 'age'`; number-kind input gets `inputmode="numeric"`.
- [ ] **Step 2:** Bump `VERSION` in `service-worker.js`.
- [ ] **Step 3:** Run `tests.test_offline_shell` and the local app: walk `"komor betha"` in the browser (Playwright script in scratchpad), screenshot the progress line, check no console errors.
- [ ] **Step 4: Commit** — "Show interview progress and a clear age error"

### Task 6: Synthetic interview cases, evaluation and CI

**Files:**
- Create: `ml/generate_history_interview_dataset.py` → `data/triage/history_interview_cases.csv.gz`
- Create: `ml/evaluate_history_interview.py` → `backend/app/modules/docs/history_interview_evaluation.json`
- Modify: `ml/evaluate_interview.py` (journeys answer until the interview ends) and regenerate `backend/app/modules/docs/interview_evaluation.json`
- Modify: `.github/workflows/ci.yml` (generate + diff-check the new report beside the existing interview diff)
- Modify: `.gitignore` if `data/triage/*.gz` is ignored (whitelist the new file)
- Test: `backend/tests/test_history_taking.py` (class `SyntheticEvaluationTests`)

**Interfaces:**
- Dataset columns: `case_id, complaint, language (bn|bl|en|mixed), note, age_band (child|adult|older), age, sex, profile (benign|worsening|red_flag), answers_json, expected_elements (|-joined ids), expected_min_level, expect_emergency (0/1)`. SEED `20261223`. Notes built from `SYMPTOMS[trigger][lang]` surface forms (mixed = bn form + en form). Profiles: benign = `no`/first benign option/`mild`/`better`; worsening = `severe`/`worse`; red_flag = the answers that trigger that template's flag or floor from Task 4 (templates with no flag/floor get only benign and worsening).
- Evaluator runs each case through `next_questions` (answering from `answers_json`, default `"unknown"`) then `triage_symptoms(..., use_llm=False)`. Report keys: `cases`, `essential_coverage` (per complaint and overall), `safety_first_rate`, `cap_respected_rate`, `repeat_free_rate`, `red_flag_emergency_rate`, `benign_false_emergency_rate`, `never_lowered_rate`, `scope` ("synthetic").
- `--summary PATH` option like `evaluate_interview.py`.

- [ ] **Step 1: Write failing test** `test_report_meets_targets`: load the committed report; assert `cap_respected_rate == 1.0`, `repeat_free_rate == 1.0`, `safety_first_rate == 1.0`, `never_lowered_rate == 1.0`, `red_flag_emergency_rate == 1.0` (for emergency-flag profiles), `benign_false_emergency_rate == 0.0`, overall `essential_coverage >= 0.95`.
- [ ] **Step 2: Run, expect FAIL (file missing).**
- [ ] **Step 3: Implement generator and evaluator; run both; fix engine defects they reveal (in Tasks 3–4 files) rather than weakening targets.**
- [ ] **Step 4: Update `ml/evaluate_interview.py`, regenerate both reports, add CI steps; run `tests.test_history_taking` → PASS.**
- [ ] **Step 5: Commit** — "Add synthetic doctor-interview cases and score every template"

### Task 7: Docs, full verification, push

**Files:**
- Modify: `docs/adaptive_symptom_interview.md` (new order, cap, templates, escalation table, Bangla-review note, evaluation numbers)
- Modify: `README.md` (one line on the doctor-style interview and its report)

- [ ] **Step 1:** Write the docs from the generated report numbers.
- [ ] **Step 2:** Run the full suite (base command with `discover -s tests`) → `OK`; `.venv/Scripts/python.exe -m ruff check backend ml scripts tools` → `All checks passed!`.
- [ ] **Step 3:** Restart the local API (task started earlier) and walk three journeys (Bangla fever, Banglish chest pain, English urinary) through the browser.
- [ ] **Step 4:** Commit "Document the doctor-style interview", then `git push origin main` (normal push).
