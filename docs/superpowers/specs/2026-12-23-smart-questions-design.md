# Smart symptom questions — design

## Why
A patient gives symptoms, age and temperature. Today the follow-up questions
come from a fixed list per complaint (how long, how bad, better or worse, sex,
and the complaint's template), typically 8–10 of them, and:

- the temperature is mostly ignored (a patient at 39.5 °C is asked whether they
  measured their temperature; 39 °C with a headache is not counted as fever);
- the answers do not move the likely cause: lower-right stomach pain with fever
  and vomiting gives the same "common causes for this symptom" as no answers,
  because the 41 conditions are described only by symptoms. Age is accepted by
  the ranking but never used.

The owner wants few, important questions, built from everything the patient
gave, and a closer answer at the end.

## Goals
- Questions chosen for this patient from their symptoms, age, temperature and
  earlier answers; they change when any of those change.
- Few: danger checks, then usually 3–5 questions, never more than 5.
- Every answer counts toward the likely cause. The result names the top 1–3
  likely causes with a rough chance and the reasons, in Bangla and English.

## Non-goals
- No LLM-written questions or answers.
- SMS, IVR and CHW visits keep today's short interview (danger checks and how
  long).
- Not a diagnosis. Wording stays "possible", and the advice stays urgency-led.

## Anti-goals (a failure even if it works)
- A danger sign missed or asked late, or an urgency lower than today's for the
  same answers.
- A named cause shown with a confident chance on thin evidence (one everyday
  symptom and nothing else).

## Approaches
- **Smart questions (chosen):** teach each condition what age, temperature,
  duration and answers point to it; choose each question by how well it
  separates this patient's top candidates; stop when one is clearly ahead.
- Trim the current lists: quick, but answers would still not change the cause.
- AI-written questions: flexible, but unsafe to rely on, needs the internet,
  and cannot be tested the same way twice.

## Design

### 1. Evidence the ranking uses (`backend/app/ai/conditions.py`, `differential.py`)
Each condition may gain:
- `age`: a multiplier per band — child (<12), young adult (12–39), middle
  (40–59), older (60+). Example: heart attack ×0.1 under 30 and ×1.5 at 60+;
  ear infection ×2 in children.
- `duration`: the days in which it typically presents, `{min, max}`. Inside
  the range ×1.5, outside ×0.4, unknown ×1. This replaces `duration_days_min`
  (TB: min 14).
- `answers`: a multiplier per answer to a question. Example: abdomen site
  lower right → appendicitis ×3, peptic ulcer ×0.4; chest pain pressure-like →
  heart attack ×2.5; worse on exertion → heart attack ×2; fever pattern rising
  step by step → typhoid ×2; chills with shaking → malaria ×2, kidney infection
  ×2.
- Temperature becomes evidence for every condition: measured ≥ 38.0 °C counts
  as fever, ≥ 39.5 °C as high fever, and below 37.5 °C as fever denied.

The score stays the same transparent product, with these factors added. Each
factor that changed a condition's score is recorded as a reason ("lower-right
pain", "fever 38.6 °C", "age 22").

### 2. Choosing the next question (`backend/app/ai/follow_up.py`)
1. **Danger checks:** unchanged, and asked first as today (one page on the web,
   with "None of these").
1a. **Urgency checks:** a question whose answer would complete an urgency rule
   for what is already known is asked next. Examples: side pain when burning
   urine and fever are known (kidney infection), or how long when there is a
   cough (14 days or more means a TB test). These rules raise urgency even
   when they barely change the likely cause, so they are not left to
   information gain. They count toward the 5.
2. **Smart questions:** the candidates are
   - the supporting symptoms of the current top 5 conditions not yet known;
   - questions in the answer tables of those conditions;
   - how long, when the top candidates' duration ranges differ;
   - age, sex or pregnancy, when the form did not give them and they change the
     top candidates or a danger rule;
   - "how bad" or "getting worse", only when "severe" or "worse" could raise
     the urgency above its current level.

   Each candidate is scored by the expected information gain over the top
   candidates' chances. The answer likelihoods come from the multipliers,
   normalised over that question's answers. The best one is asked.
3. **Stop** when the top cause has a chance ≥ 60% and at least twice the next
   one, when no question gains more than 0.05 bits, or after 5 smart questions.
   Danger checks do not count toward the 5.

What is retired: the fixed per-complaint order, the cap of 8, and the grouped
complaint pages. The danger page grouping stays.

The question texts and options come from the reviewed question bank (today's
templates and knowledge-base questions); no new question is written on the
fly. The doctor's summary (`history`) still lists every question and answer.

### 3. The result
`likely_causes`: up to 3 conditions with a chance of at least 10%. Each has
its Bangla and English name, the chance rounded to 5%, and its reasons. It
stays empty, with the honest "cannot narrow this down yet" message, when the
evidence is thin (one everyday symptom and nothing else known). The urgency
level and its floors are computed as today and are never lowered.

### 4. The web page (`frontend/triage.html`)
- Danger checks: one page, as now.
- Each smart question on its own short screen. Tapping an answer moves on at
  once; typed answers (age, days) use a button. The line reads
  "Question 2 of up to 5" / "প্রশ্ন ২ / সর্বোচ্চ ৫".
- Result: "Most likely: Appendicitis (about 70%)", the reasons, then
  "Also possible" with the others.

### 5. Proof (`ml/`)
- A new set of about 150 clinical vignettes, written independently of the
  multipliers from standard textbook presentations. Each covers a condition,
  age, sex, temperature, days, a note (Bangla, Banglish or English), and how
  the patient would answer each question.
- The evaluator walks each vignette through the real engine and reports:
  - top-1 and top-3 accuracy against today's ranking on the same vignettes;
  - median and largest number of smart questions;
  - danger questions first (100%) and emergencies caught (100%);
  - never less urgent than today's result (100%).
- The existing 1,268 synthetic history cases keep their safety measures:
  emergencies caught, urgency floors reached for their own reason, and never
  lowered. They drop the measures of the old design (template points covered,
  cap of 8).
- CI regenerates both reports and fails on any difference.

The multipliers, vignettes and Bangla wording are written from standard
references and must be reviewed by a clinician before clinical use. The docs
will say so.

## Left to the builder
- The exact multiplier values, within the rule above.
- The vignette wording.
- The visual layout of the result card, following the current styles.

## Calls made during the build
Each was needed to meet the goals above; each is open to review.

- **Urgency checks are not cut by the cap.** Like danger checks, they can
  raise the level. The cap of 5 limits the questions asked only to find the
  cause. A woman of unknown age with blood in her urine otherwise lost the
  kidney-infection side-pain question. When it happens the line reads
  "Question 6 of up to 6".
- **Answers count both ways.** An answer's multiplier is normalised over the
  question's options, so an answer that does not fit counts a little against
  the condition, and the question chooser predicts the same update the scoring
  applies. Without this a question could look as if it added confusion.
- **A symptom a condition does not explain counts against it** (×0.4, or ×0.85
  for vague complaints). Without it, flu outranked pneumonia for chest pain
  with fever.
- **Room for a cause outside the knowledge base**, so one symptom matching one
  condition never reads as 100%.
- **High fever starts at 38.9 °C (102 °F)**, the line the temperature
  question uses. A moderate reading leaves a high fever open instead of
  denying it.
- **Chest pain asks what the pain feels like** as an urgency check: it is
  what separates a heart attack from the lungs.
- **A smart-chosen question that is itself a danger sign** (blood in the
  stool) is shown and counted as a danger check.
- **"Today's ranking" in the report is the note alone** (symptoms, age and
  temperature, same engine), since the old ranking ignored the evidence.
- **The urgency-floor measure counts floors that could change the outcome**:
  "severe" in a case already at a doctor's visit changes nothing, so it is no
  longer asked there.
- **Everything scored on one fixed date**, because the chances follow the
  season.

## Revision after the user's feedback and the final review (2026-12-23)

The user reported, after trying the interview with "জ্বর, বমি, দুর্বল লাগে":
a man was asked about periods; questions should stay with the symptoms they
gave; a serious illness should get more questions until it is confirmed, then
the result; and the two buttons under the note were unclear. The final
whole-branch review then found the level could drop below the old interview
for some patients. Calls made:

- One guard, `applies_to_patient`, filters every question whatever chose it:
  no period or pregnancy question for a man, a child or a woman over 50. The
  blood-loss question is worded by sex, and never includes blood in vomit (an
  emergency, asked among the danger checks; a yes here only sets a GP visit).
- Urgency checks are found by simulation (`rule_urgency_check`): every answer
  of every pending history question is tried through the triage's emergency
  gate, rules (`special_rules`, shared with the triage) and history floors.
  This replaced the hand-kept list as the source of truth; the list remains
  only for clinical order. Cost: 50 to 140 ms per web page.
- Seriousness: `serious` marks dengue, typhoid, malaria, TB, hepatitis and
  kidney disease. A serious illness at 15% keeps the interview from stopping
  on a milder leader; one that leads or reaches 35%, and was raised by the
  answers (×1.25 over the note alone), extends the cause-finding limit from 5
  to 8. Without the "raised by the answers" condition every fever in the
  monsoon took 8 questions, which the user had complained about before.
- Relevance: a 1.25 bonus for the checklist questions of the patient's own
  complaints and the symptoms in the same complaint; complaint checks opened
  only by an interview answer (eye injury after "yes" to eye pain) are not
  asked. Every question carries a reason line; the page shows what the note
  was understood to say.
- A measured temperature means fever is never asked; an unreadable note keeps
  its clarifying question when a temperature is given.
- Likely causes need two pieces of clinical evidence (not age or days). A
  red-flag cause named at 50% raises the level to a GP visit today (specialist
  at acuity 1); any named cause adds its own advice (the NS1 test for dengue).
- Buttons: "Optional: find symptoms in your words with AI" (never gives the
  result) and "Answer a few questions and see the result".
- Deferred: information gain for "how long" is not exactly Bayesian (the
  reviewer found −0.12 bits on one rare combination); it only affects whether
  duration is chosen, and duration is usually an urgency check now.

