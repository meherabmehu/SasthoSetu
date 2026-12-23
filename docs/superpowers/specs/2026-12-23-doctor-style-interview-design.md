# Doctor-style symptom interview — design

Date: 2026-12-23 · Status: approved (approach "full, cap of 8")

## Why

When a patient types symptoms, the follow-up questions should feel like a
careful doctor taking a history: standard, driven by what the patient said,
covering age and the other basics. Today most complaints get one or two
questions (a danger check and "how long?"), age is used only if typed into the
optional box, sex/pregnancy/long-term illness are never asked, some questions
are wrong ("komor betha" is asked "Do you have knee pain?"), and common
phrasings fall through to "What is your main symptom?". The answers also barely
reach the final assessment, so better questions alone would change little.

## Goals

- A structured history of **up to 8 questions**, one per screen, in a fixed
  clinical order: danger signs → basics → complaint-specific history →
  severity/course → context.
- Reviewed **complaint templates** for 15 common complaints, in Bangla and
  English, built on the standard history elements (site, onset, character,
  radiation, associated symptoms, timing, aggravating factors, severity).
- Age, sex and pregnancy asked **only when not already known and only when
  they matter**.
- Answers **change the result**: specific answer patterns escalate urgency or
  add a symptom; a structured history summary is returned for the clinician.
- Fix the wrong question mappings and add missing common phrases.
- A **synthetic interview-case dataset** that scores every template
  automatically.

## Non-goals

- No LLM-generated questions. The bank stays explicit and auditable (the
  project's existing rule in `app/ai/follow_up.py`).
- No diagnosis wording. Questions gather history; triage stays rule-based.
- No new answer widgets. The screen already supports tap-choice with any
  options, number, duration and free text.

## Anti-goals (failure even if it "works")

- A danger sign asked late, or cut off by the cap.
- An answer that **lowers** urgency. Answers may only escalate or add facts.
- Repeating something the patient already said (age in the form, duration in
  the note, a symptom already reported or denied).
- Asking sex or pregnancy when it cannot change anything.

## Constraints

- Safety-first engine already exists: `next_questions()` returns one question
  per call; emergency flags stop the interview; red-flag questions have
  priority ≥ 112. All of that stays.
- Existing invariants in `backend/tests/test_follow_up.py` (one question per
  turn, no repeats, every interview finishes, emergency ends it) stay; tests
  that pin today's short sequences are updated to the new behaviour.
- `ml/evaluate_interview.py` output is diff-checked in CI, so it is
  regenerated with the new journeys.
- Bangla wording is written by us and must be flagged for native clinical
  review in the docs.

## Approaches considered

1. **Short (4–5 questions).** Low drop-off, thin history. Rejected by the user.
2. **Full, capped at 8, ordered so the most important come first.** Chosen.
3. **LLM-generated questions per patient.** Most "natural", but not
   reproducible, can forget a red flag, and conflicts with the auditable-bank
   rule. Rejected.

## Design

### Question order and the cap

Each question has a tier; within a tier, template order. The interview asks
the highest-priority unanswered applicable question each turn.

| Tier | Questions | Notes |
|---|---|---|
| 1 Safety | existing red-flag/danger questions (priority ≥ 112) | **Exempt from the cap**: a danger question that becomes relevant late is still asked. A "yes" ends the interview as today. |
| 2 Basics | age (number), duration, sex (when the template marks it relevant), pregnancy (female 12–50 when relevant) | Skipped if the form, the note or an earlier answer already gave it. |
| 3 Complaint history | the complaint template's questions | Standard elements, tap-choice where possible. Associated-symptom questions use the existing `symptom:<id>` yes/no so they flow into extraction. |
| 4 Severity and course | how bad (mild/moderate/severe), getting better/same/worse | Once per interview, not per complaint. |
| 5 Discriminators | existing knowledge-base questions (`_knowledge_question`) | Only when they could change the differential, as today. |
| 6 Context | long-term illness (single choice incl. "none"/"several"), regular medicines (free text, optional) | Asked when age ≥ 40, pregnant, or the template marks it relevant, and space remains. |

**Cap:** at most 8 non-safety questions per interview, counted from the
answers already given. When several complaints are present (e.g. fever and
cough), templates are merged, de-duplicated by history element, and the most
acute complaint's template goes first.

**Stopping:** the interview ends when (a) an emergency flag fires, (b) the cap
is reached, or (c) nothing applicable remains. "Not sure" counts as answered.

### Complaint templates (15)

fever · headache · chest pain · abdominal pain · cough · breathing difficulty ·
diarrhoea/vomiting · urinary symptoms · back/joint pain · rash/itching ·
dizziness · sore throat · eye problems · weakness/fatigue · pregnancy-related.

Each template lists 4–6 questions, for example:

- **Chest pain:** where exactly (centre / left / right / all over); what it
  feels like (pressure-squeezing / sharp / burning); does it spread to arm,
  jaw or back; worse on exertion; sweating or breathlessness with it.
- **Abdominal pain:** where (upper / around navel / lower right / lower left /
  all over); constant or comes and goes; vomiting with it; last bowel movement
  normal; for women 12–50, pregnancy or missed period.
- **Urinary:** burning; going more often; fever or shivering; pain in the side
  or back; blood in urine.
- **Fever:** measured temperature; shivering; pattern (constant / comes and
  goes); rash; recent travel or mosquito exposure is **not** asked (low yield
  in Bangladesh where dengue is endemic everywhere) — the dengue warning
  question already covers the dangerous part.

Templates live in a new module `backend/app/ai/history_taking.py` as data
(question id, element, en, bn, kind, options, trigger symptoms, effects).

### Answers that change the result (escalate-only)

Implemented as explicit rules beside `interview_safety_flags`, each with a
test, e.g.:

- Chest pain that is pressure-like **and** spreads to arm/jaw, or comes with
  sweating → emergency (possible heart attack).
- Headache with stiff neck and fever → emergency.
- Burning urine + fever + side/back pain → at least GP visit, marked urgent
  in person (possible kidney infection).
- Cough ≥ 14 days, or with weight loss/night sweats → at least GP visit with
  a TB-test recommendation.
- Pregnant (or missed period) with abdominal pain or bleeding → emergency;
  pregnant with severe headache or blurred vision → emergency.
- Severity "severe" or course "getting worse" → never below GP visit.
- Age answer feeds the existing age-based rules exactly like the form field.

The triage response gains a `history` block: the questions asked and the
answers, bilingual, so a doctor reviewing the case sees a structured history.

### Wording and lexicon fixes

- Add "bukay/buker betha", "buke betha korche", "প্রস্রাবে জ্বালা",
  "prosrabe jala", "prosrab e jalapora" and similar common variants.
- Remove the wrong generated-bank mappings ("can't focus" / "can't walk" →
  breathing trouble, "slow pulse" → palpitations) and audit the rest.
- Stop the knowledge-base tier from asking body-part-mismatched questions
  (knee pain for back pain) when a template already covers the complaint.

### UI

One question at a time as today, plus a progress line ("Question 3 of up to
8" / "প্রশ্ন ৩ / সর্বোচ্চ ৮"). The form's age box, if filled, skips the age
question. No other screen changes.

### Synthetic dataset and evaluation

`ml/generate_history_interview_dataset.py` writes
`data/triage/history_interview_cases.csv.gz`: complaint × language
(bn/bl/en/mixed) × age band × sex × answer profile (benign / worsening /
red-flag), each with the history elements a doctor would expect asked and the
expected outcome. `ml/evaluate_history_interview.py` runs every case through
the real engine and writes
`backend/app/modules/docs/history_interview_evaluation.json`:

- essential-element coverage per complaint;
- danger questions asked before any non-safety question;
- cap respected; no repeats;
- red-flag profiles reach emergency, benign profiles never do;
- answers never lower urgency.

A unit test runs a fixed sample; CI diff-checks the report like the existing
interview evaluation.

## Left to the builder

- Exact wording of each question (keep it short, plain, Bangla first), within
  the elements above.
- Option lists for choice questions.
- Tie-break order inside a tier when two templates merge.
- Whether the knowledge-base mismatch fix is a filter on body-region or a
  rule "templates suppress tier 5 for the same complaint".
