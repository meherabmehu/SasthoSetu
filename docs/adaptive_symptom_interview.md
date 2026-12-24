# Adaptive symptom interview

SasthoSetu now treats a first symptom as the start of an interview, not as a
diagnosis. The same question engine accepts typed text, a voice transcript,
and reported symptoms entered from the skin, X-ray, eye and oral screening
pages. API clients can also submit canonical observations from a form or
record. The image type selects relevant questions. The image type alone
supplies no patient symptoms.

## Runtime flow

1. Normalize the input into the shared symptom vocabulary.
2. Ask presentation-specific questions. A fever presentation receives fever,
   dengue, hydration, and enteric-fever questions; a chest-pain presentation
   receives cardiac red-flag questions instead.
3. Carry answers forward by stable question ID. The backend builds additional
   questions from missing symptoms in the condition knowledge base. Explicit
   symptom answers and reported duration are available to the triage service.
   Recognised emergency signs skip the interview.
4. Run the existing deterministic red-flag layer, transparent differential,
   evidence retrieval, and ML severity model.
5. Keep the output as decision support. It never confirms a disease and never
lets an LLM downgrade an emergency route.

The API is `POST /v1/triage/follow-up` and accepts `symptoms`, `answers`,
`observed_symptoms`, `modality` (`text`, `voice`, `image`, `record`, or
`form`), an `image_kind`, and a question limit. The browser symptom flow calls
it before creating a triage session.

The runtime asks one question at a time and reevaluates after every answer.
A routine fever and cough note gets a breathing check first, then the
doctor-style history described below. A reported emergency goes straight to
triage. Multiple
independent warning signs can need more checks. A negative answer skips
equivalent checks, and known details are not asked again. The browser moves
to the result automatically when the server has no relevant question left.
Each question identifies its source in `question_basis`, either the
curated bank or a missing symptom in the condition knowledge base. The
generated corpus remains available for offline evaluation.

## Smart questions

The questions are chosen for this patient from everything they gave: the
symptoms in the note, the age and measured temperature from the form, how long
it has lasted, and every answer so far. Change any of these and the questions
change. No question is written on the fly: every text and option comes from
the reviewed bank in `backend/app/ai/history_taking.py` and the curated
interview, so the Bangla wording is fixed and reviewable. No question is
written by an LLM.

1. **Danger checks first**, as before. A "yes" ends the interview as an
   emergency. A question that would complete a danger combination counts as
   one: sweating with chest pain, a stiff neck with headache and fever, and
   "does it spread" once the chest pain is pressure-like. On the web they share
   one page, with "None of these" / "এগুলোর কোনোটিই নয়".
2. **Urgency checks**: any question whose answer could raise today's level.
   `rule_urgency_check` in `backend/app/ai/follow_up.py` tries every answer
   of every pending history question through the triage's own steps (the
   emergency gate, the rules in `special_rules`, which the triage itself now
   calls, and the history floors). A question is asked when some answer would
   raise the level, make a visit urgent, or open a danger question (how long a
   fever has lasted opens the dengue check). Those that could reach an
   emergency come first. No list has to be kept by hand, so a new rule is
   asked for by itself. Age, sex and pregnancy come before them when they
   decide a rule, and `urgency_question` in `backend/app/ai/smart_questions.py`
   keeps the clinical order for a few chains (burning, then fever, then side
   pain). Urgency checks are never cut by the limit.
3. **The most informative question** (`smart_question`): the knowledge base
   gives every condition the answers, ages and durations that fit it
   (`EVIDENCE` in `backend/app/ai/conditions.py`). The interview works out each
   condition's chance from all the evidence, then asks the question expected to
   tell the six leading causes apart best (expected information gain). It
   predicts each answer's effect with the same numbers the scoring uses, so it
   expects what will actually happen.

The interview stops when one cause is clearly ahead (at least 60% and twice
the next), when no question would tell the causes apart, or after **5**
cause-finding questions. Every choice question has a "Not sure" answer.

**Seriousness.** Dengue, typhoid, malaria, TB, hepatitis and kidney disease
are marked `serious` in the knowledge base, next to the red-flag conditions
(heart attack, stroke, meningitis, appendicitis, pneumonia, cholera and
others). While a serious illness keeps at least a 15% chance, the interview
does not stop on a milder leader, and the chooser also values questions that
settle "serious or not". Once the answers point to a serious illness (it
leads, or reaches 35%, and the answers raised it by a quarter over the note
alone), up to **8** cause-finding questions may be asked, and the page says
why. When the answers confirm it, the interview stops and shows the result.
A fever that starts with dengue ahead only because of the season does not
get the longer interview.

**Fits the patient.** Every question passes `applies_to_patient` in
`history_taking.py`, whatever chose it: period and pregnancy questions are
never put to a man, and never to a girl or woman outside 12 to 50. The
tiredness question about blood loss is worded by sex: a man is asked about
black stools or recent blood loss, never about periods. It never mentions
blood in vomit, which is an emergency asked among the danger checks.
A complaint's own checks (an eye injury, leg numbness) are asked only for a
complaint the patient came with, not for an eye pain agreed to during a
fever interview; danger symptoms such as a stiff neck are always kept.

**Related to what the patient said.** Among equally useful questions, the
doctor's checklist for the patient's own complaints wins (chills and pattern
for a fever, how many times for vomiting, loose stools with vomiting). Each
question carries `reason_en` / `reason_bn`, shown under it: "About your
fever", "To find the cause. You said: fever, vomiting and weakness", or "To
make sure a serious cause is not missed". The page also shows what the note
was understood to say (`symptoms_understood`), so a missed symptom can be
fixed before answering. Ages are read from "35", "৩৫", "35 bochor" or "6 mash" (an infant);
"2 bochor 6 mash" is read as 2 years, and a negative age is refused.

How the evidence counts:

- A measured temperature is evidence: 38 °C or more is a fever, 38.9 °C
  (102 °F) or more a high fever, and below 37.5 °C rules out fever unless the
  patient described one. A moderate reading leaves a high fever open for the
  chances, because a fever that comes and goes may have been higher earlier,
  but with any reading the interview never asks about fever or high fever.
  A note nobody could read still gets "What is the main symptom?" when a
  temperature is given.
- Age bands (child, young, middle, older) and the usual duration move a
  condition up or down.
- An answer that fits a condition counts for it, and an answer that does not
  fit counts a little against it ("no chills" against malaria).
- A symptom a condition does not explain counts against it; vague complaints
  such as tiredness count only a little.
- Some room is kept for a cause the knowledge base does not hold, so one
  symptom that matches one condition never reads as certain.

On the web, the danger checks share a page; each later question has a screen
of its own, because it is chosen from the answers before it. Tapping an answer
moves on at once (a keyboard user still presses the button); typed answers use
the button. The line reads "Question 2 of up to 5" / "প্রশ্ন ২ / সর্বোচ্চ ৫";
past the limit it reads "An extra safety question" / "একটি অতিরিক্ত নিরাপত্তা
প্রশ্ন". The two buttons under the note are "Optional: find symptoms in your
words with AI", which only suggests symptoms for the patient to tick and never
gives the result, and "Answer a few questions and see the result", which runs
this interview and the reviewed rules on SasthoSetu's own server.
SMS, IVR and CHW visits keep the safety interview with the duration question.

The result names up to three **likely causes** (`likely_causes` on the triage
response), each with a rough chance rounded to 5% and its reasons in Bangla and
English: "Most likely: Appendicitis (about 75%), because of the lower right
pain, temperature 38.6 °C, age 22…", then "Also possible". It stays empty
unless at least two pieces of clinical evidence (symptoms, a fever reading,
answers) support the leader: age and days sharpen the chances but name
nothing on their own, so "ear pain" at six is not "middle ear infection, about
90%". A likely cause of 50% or more also names the result and adds its own
next step ("Get a dengue NS1 test…"). When that cause is a red flag, the level
rises to at least a doctor's visit today (a specialist for the most urgent
ones, such as a heart attack), because "most likely appendicitis" next to
"teleconsult" reads as permission to wait. The likely cause never lowers the
level.

Answers can only raise urgency, never lower it:

| Answers | Result |
|---|---|
| Pressure-like chest pain that spreads to the arm, jaw, neck or back, or comes with sweating | Emergency |
| Headache with a stiff neck and fever | Emergency |
| Pregnant (or missed period) with abdominal pain, bleeding, blurred vision, less baby movement, or a severe headache | Emergency |
| Back pain with leg numbness or loss of bladder or bowel control | Emergency |
| Sudden loss of vision | Emergency |
| Burning urine with fever and side pain | At least a GP visit, today in person |
| Cough for 14 days or more, or with weight loss or night sweats | At least a GP visit, with a free TB test at a DOTS centre |
| Coughing up blood; unable to swallow saliva | At least a GP visit, today in person |
| An eye injury or chemical in the eye; a rash with sores in the mouth or eyes | At least a specialist, today |
| "Severe" or "getting worse" | At least a GP visit |
| Tiredness with black, tarry stools or recent heavy blood loss (or very heavy periods, asked only of women) | At least a GP visit, today in person |
| A red-flag cause named as most likely (50% or more) | At least a GP visit today in person; a specialist for heart attack, stroke and the other most urgent ones |
| Dizziness with fainting | At least a GP visit, today in person |

The triage response carries `history` (each question and answer in Bangla
and English, for the reviewing doctor) and `history_findings` (the rules
above that fired).

The Bangla wording is short and plain but has **not yet been reviewed by a
Bangla-speaking clinician**. That review is needed before clinical use.

The multipliers, the vignettes below and the Bangla wording are written from
standard references and have **not yet been reviewed by a clinician**. That
review is needed before clinical use.

### Clinical vignette evaluation

`ml/clinical_vignettes.py` holds 137 hand-written vignettes: textbook
presentations of 30 everyday conditions (126) and 11 emergencies, in Bangla,
Banglish and English, each with age, sex, temperature, days and how the patient
would answer. They were written from standard clinical teaching, not from the
knowledge base's numbers, and the numbers were not tuned to them afterwards.
`python ml/evaluate_smart_questions.py` walks each one through the real engine
and writes `backend/app/modules/docs/smart_question_evaluation.json`. The
chances follow the season, so every vignette is scored on one fixed date. CI
regenerates the report and fails on any difference.

| Measure (137 vignettes) | Note, age and temperature only | After the questions |
|---|---|---|
| Right cause ranked first (126 everyday vignettes) | 78% | 95% |
| Right cause in the top three | 93% | 97% |

| Safety and length | Result |
|---|---|
| Danger questions asked before any other question | 100% |
| Emergencies ending as an emergency (11) | 100% |
| Answers lowering the result below the note alone | 0% |
| Cause-finding questions (median, most; most only while a serious illness was suspected) | 0, 8 |
| Urgency checks (median) | 3 |
| Questions in all, with the danger checks (median) | 5 |
| A likely cause named / named correctly | 75% / 99% |

The urgency checks are mostly questions about the patient's own complaint, so
in most vignettes they settle the cause before a cause-finding question is
needed. Fewer causes are named than before because one symptom with an age or
a duration no longer counts as enough evidence; the ones named are right more
often.

What the note already says counts as answered. "Watery stool 7 times since
morning" answers how many times; "fever comes and goes with shivering"
answers the fever pattern and the chills question; a denial ("no shivering")
answers it the other way. A vague "many times" is still asked. And when the
usual five questions are used up while a dangerous cause (cholera, say) is
still in the top two at 25% or more, the interview carries on to the longer
limit of eight, unless the leading cause is itself already settled as
dangerous. Together these took cholera from 1 in 4 vignettes ranked first to
4 in 4, and malaria from 3 in 5 to 4 in 5, at the cost of four or five extra
questions in three cholera vignettes.

Known weak spots: malaria (60%) and cholera (25%) are often not ranked first, because the
knowledge base has no chills or stool-frequency evidence for the conditions
they are confused with, so those questions seldom win; that needs clinician-set
numbers, not tuning to these vignettes. Some everyday wordings are not yet read
by the symptom extractor ("pete khub betha", "matha ek pashe betha",
"dant betha", "pressure beshi"), and those vignettes are kept as written.

### Synthetic history safety evaluation

`python ml/generate_history_interview_dataset.py` writes 1,728 synthetic cases
to `data/triage/history_interview_cases.csv.gz`: every template × Bangla,
Banglish, English and mixed notes × child, adult and older patients × female
and male × benign, worsening ("severe" and "getting worse"), getting worse
("moderate" but "getting worse") and red-flag answers, plus 460 cases with two
complaints together (fever with headache or cough, chest pain with fever,
abdominal pain with vomiting, headache with dizziness). Each case lists the
lowest acceptable result and the urgency finding it should reach, taken from
the rules above. `python ml/evaluate_history_interview.py` runs every case
through the real engine and writes
`backend/app/modules/docs/history_interview_evaluation.json`; CI regenerates
both and fails on any difference. With the smart questions these cases keep
the safety measures only; how well the questions find the cause is measured on
the vignettes above.

| Measure (1,728 synthetic cases) | Result |
|---|---|
| Danger questions asked before any other question | 100% |
| Red-flag answers ending as an emergency | 100% |
| The lowest acceptable result reached | 100% |
| The case's own finding fired, where it could change the outcome (696 cases: it raises the level or calls for care today) | 100% |
| Benign answers wrongly ending as an emergency | 0% |
| Answers lowering the result below the note alone | 0% |
| At most 5 cause-finding questions (8 while a serious illness is suspected), urgency checks never cut; no question repeated | 100% |
| Questions beyond the danger checks, urgency checks included (median, most) | 5, 9 |
| The web page's path at least as urgent as one at a time, with the same findings | 100% |

"Severe" or "getting worse" in a case already at a doctor's visit changes
nothing, so the interview no longer asks it there; the old design's measures
(template points covered, cap of 8, pages) are retired.

The final review of the smart questions compared them with the interview they
replaced, patient by patient, and found the level could drop: a pregnant
woman with a headache answering "severe", or with blurred vision; a pregnant
woman with vomiting and belly pain; fever with burning urine or a sore throat
lasting five days with dengue warning signs; "moderate but getting worse";
a week-long cough with night sweats and weight loss. The hand-kept list of
urgency checks had missed those rules. The checks are now found by trying
the answers through the triage itself, and each of those patients is a test
in `backend/tests/test_urgency_regressions.py`.

Running these cases against the smart questions found two safety gaps, both
fixed: an itchy skin complaint no longer asked about sores in the mouth or
eyes, and "blood in urine" never reached the kidney-infection side-pain
question (it now asks burning, fever and side pain, and the cap never cuts
them).

Under the old design, building the evaluation and walking the browser found and fixed five
defects: severity was cut off by the cap in most interviews (so "severe"
could not raise the result); the back-pain numbness question was cut off the
same way; "joint swelling" was read as general body swelling, which led to
kidney and heart questions; a "yes" to fever pushed the urinary questions
aside; and with "blood in urine" the side-pain question never fitted, so the
urinary template now asks burning, fever and side pain first.
A whole-branch review then found and fixed more: a sweating or stiff-neck
question that would have made the case an emergency could be cut by the cap;
"pregnant" in the note did not count for the pregnancy danger rules; sex was
asked of children and older patients for no reason; chip-confirmed symptoms
used up questions; severity was cut when two complaints were merged; and the
IVR repeated a choice question it could not map to a key.
These are synthetic cases scored against the reviewed rules. They show that
the engine follows its own rules, not that the rules are clinically complete.

## Knowledge-base questions, clarification and other channels

Outside the reviewed checks, the interviewer uses the same selection rule for
every condition in the knowledge base. It checks whether a missing symptom
could trigger an existing safety rule, change the triage advice, distinguish
close candidates, or add evidence to a single-symptom note. An uncertain or
unhelpful answer ends diagnostic exploration while leaving relevant safety
checks eligible. If no useful question is available, the interview ends.

If no symptom is recognized, the API offers one clarification and returns
`insufficient_information` if the reply stays unclear. It then directs the
user to the existing clinical-review result. The rural sandbox accepts
`adaptive: true` for SMS, IVR and community health worker submissions. A
gateway or worker client can resend the original input with the returned
question ID and an `answers` value. IVR includes the keypad answer mapping: 1 yes, 2 no, 3 not sure; a number of
days for how long; and one key per answer, read out in order, for any other
choice. SMS, IVR and CHW ask only the danger questions and how long, not the
full history, because each question costs a message or a minute of a call.
Pending assessments do not create a triage record. `finish: true` lets a client
proceed to assessment with the information collected so far.

Run `python ml/evaluate_interview.py` for the synthetic interview regression
suite. Each journey answers the whole history; it checks that the danger
question comes first, that the scenario's question is asked, the stop
condition and the final emergency decision across language and input variants. CI publishes the CSV
alongside model metrics. These examples are held out from training.

## Clinical grounding

The initial bank covers dengue warning signs (severe abdominal pain, repeated
vomiting, bleeding, hydration and urine), enteric fever patterns (prolonged or
gradually rising fever, abdominal symptoms, constipation/diarrhoea, exposure),
respiratory danger, cardiac danger, dehydration, pregnancy, and major
co-morbidities. These are screening questions, not diagnostic criteria.

References used when designing the bank:

* WHO dengue Q&A: https://www.who.int/news-room/questions-and-answers/item/dengue-and-severe-dengue
* CDC dengue clinical care: https://www.cdc.gov/dengue/hcp/clinical-care/
* WHO typhoid fact sheet: https://www.who.int/news-room/fact-sheets/detail/typhoid/
* CDC typhoid clinical guidance: https://www.cdc.gov/typhoid-fever/hcp/clinical-guidance/index.html

## Negation is scoped to its clause

A denial applies to the clause it sits in, and never reaches into the clause
before it. "paresthesia and energy nai" reports one-sided numbness and denies
only the fatigue; "chest pain and no sweating" keeps the chest pain.

Before this rule existed, the negation was matched against a window around
the symptom, so a trailing denial cancelled whichever symptom came first in
the note. The stroke red flag was the first casualty: a note reporting
one-sided numbness was reduced to "fatigue", the `possible_stroke` rule never
fired, and the emergency band was lost from a note that reported it. The
same held for seizure, snake bite and vomiting blood.

Two details make the scoping work:

* The clause separators are the ones patients actually join complaints with:
  the comma, the Bangla danda, and the conjunctions `and`, `ar`, `but`,
  `kintu`, `এবং`, `আর`, `কিন্তু`, `ebong`.
* `normalize()` keeps the comma and the danda as markers instead of
  deleting them. Removing punctuation also removed the evidence of where one
  clause ended and the next began.

A negation still negates inside its own clause. "no fever, cough for 3 days"
denies the fever and keeps the cough. "bleeding that will not stop" is still
read as an inability rather than an absence.

`backend/tests/test_triage.py` covers both directions: the denial does not
cross a clause boundary, and it still applies within one.

## Every corpus row is labelled the way the runtime reads it

The severity corpus is assembled by `ml/build_triage_corpus.py` from the clean
synthetic corpus, the varied synthetic corpus and the real emergency-department
presentations routed through the lexicon. Every row's label is **re-derived
from the finished text** using the same rule the serving path uses, rather
than carried over from the generator that wrote the note.

This matters because a generator can assemble a note from symptoms the
extractor reads differently. "Weight loss, night sweats and fatigue" was
written from one symptom set and read back as another, and the row carried a
label describing a picture its text did not contain. The model then learned
both answers for the same presentation, and emergency recall fell while the
safety layer kept working correctly.

Two properties now hold by construction, and both are asserted in
`backend/tests/test_ai_models.py`:

* A corpus label always equals the severity the runtime derives from the
  same text.
* A level-5 row always carries a red flag. Level 5 means one thing: the
  safety layer escalated it.

The corpus builder also writes the assembled corpus to
`data/triage/symptom_triage_dataset.csv`. It previously wrote it over the
clean corpus, which destroyed the clean corpus and left the trainer reading a
stale file.

## Data and training

`ml/generate_adaptive_interview_dataset.py` creates 24,000 reproducible
Bangla, Banglish, English, and code-switched development rows. They exercise
Bangladesh-relevant fever, dengue, typhoid, respiratory, cardiac, and
gastrointestinal pathways. They are synthetic regression data, not patient
records and not a substitute for clinician-labelled local cases. The existing
triage classifier was regenerated from the multilingual corpus and evaluated
with a held-out split; the deterministic interview bank remains the safety
authority until a clinician-reviewed question-ranking dataset is available.

The severity corpus generated by `ml/generate_triage_dataset.py` now contains
30,000 rows with a recorded `input_channel` (typed or voice transcript),
spoken-style fillers and punctuation variation across Bangla, Banglish,
English and mixed examples. The browser produces the transcript. The
classifier trains on text, and the corpus contains no raw audio.

`ml/build_triage_corpus.py` assembles the corpus the classifier actually
trains on: 30,000 clean rows, 34,000 varied rows and 1,136 real
emergency-department presentations routed through the lexicon, sampled to the
severity prior in `ml/severity_prior.py` and split by symptom combination so
no test presentation shares a symptom set with a training one.

On the current corpus the triage classifier scores 0.94 macro-F1 on the
held-out test split, with **level-5 recall 1.00** and no severe-band errors.
Level-5 recall is the gate that matters: the deterministic safety layer
escalates any red flag regardless of the model, so a missed emergency is a
model that was never going to be right anyway.

For broader disease coverage, `ml/generate_condition_dataset.py` creates
36,900 examples across 41 conditions in the condition knowledge base. It
covers cardiac, respiratory, neurological, gastrointestinal, urinary,
pregnancy, skin, metabolic, injury, and infectious presentations in Bangla,
Banglish, English, and mixed wording. `ml/train_condition_ranker.py` trains
the symptom-set ranker described below. The transparent differential and the
emergency safety layer remain the authority for patient-facing results.

Run `python ml/audit_condition_rankers.py` after regenerating the 41-condition
and 85-label research corpora. It retrains both rankers, holds out symptom
combinations, filters overlapping normalized notes, calibrates scores against
a separate validation partition and reports per-condition metrics, label
coverage and ambiguity on synthetic test notes. Audit artifacts go to
`.tmp/condition-model-audit`. The evaluation requires independent clinical
data before its results can support patient-facing disease rankings.

## The learned ranking layers

Two research rankers are served alongside the deterministic differential.

`condition_ranker.joblib` scores a symptom set and is blended into the
ordering of candidates the transparent rules already produced. The rules keep
65% of the weight and the model 35%, so the model is a second opinion rather
than the verdict. It cannot introduce a condition the rules did not find, and
it cannot move a red flag out of the time-critical position.

`global_disease_ranker.joblib` is a separate discovery tier. Its candidates are
labelled research-grade, carry `clinically_validated: false`, and are never
merged into the clinical differential.

Both layers report what they did. The triage response carries an
`understanding` block with the `ranking` and `discovery` provenance, and
`GET /ai/data-sources/status` reports whether each layer is actually
servable in the running deployment. A deployment without the artifacts falls
back to the deterministic rules alone and says so.

## Voice input

A recording is an input format, not a clinical signal. The transcript is
treated as text and runs through the same rules, the same red flags and the
same differential.

The audio is checked before it reaches a speech model. A clip that is silent,
clipped, too quiet or too short is refused with a message the person
recording it can act on. This matters because a speech model returns a
confident empty transcript for silence, and an empty transcript entering
triage would be scored as a patient with no symptoms.

The endpoint is `POST /api/v1/ai/voice/transcribe`. It accepts a multipart audio
upload and an optional age. It answers 422 for a recording the gate refuses
and 503 when no speech model is configured. The audio is decoded in memory
and discarded; it is never written to disk or stored against the patient.
The web form loads the transcript into the editable description for review
before assessment. Server-side transcription is configured independently of
the browser microphone.

`av` and `faster_whisper` are optional imports. A deployment without them
still serves the endpoint: it accepts WAV, refuses other containers with a
clear message, and points the patient at typing instead.

## Measured behaviour

`ml/generate_voice_corpus.py` renders a Bangla/Banglish speech corpus with
synthetic voices, and `ml/evaluate_voice.py` scores the whole path on it:
gate acceptance, word error rate, symptom recall and severity agreement. The
report is written to `backend/app/ai/artifacts/voice_evaluation.csv` and
`voice_evaluation.json`.

Measured on 2026-12-23 with `SPEECH_LOCAL_MODEL=SayedShaun/bengali-whisper-medium-ct2`
(Apache-2.0, CTranslate2 int8 on CPU):

| Metric (33 synthetic clips, 31 pass the quality gate) | whisper-small | Bangla medium | Bangla medium, no timestamp tokens |
|---|---|---|---|
| Word error rate | 1.134 | 0.510 | **0.376** |
| Symptom recall | — | 0.514 | **0.649** |
| Severity agreement | 0.097 | 0.323 | **0.419** |
| Emergencies caught by voice (of 15) | 0 | 5 | **8** |
| False emergencies | 0 | 0 | 0 |

Decoding with timestamp tokens made the Bangla fine-tune drop the first word
("খিঁচুনি হচ্ছে" came back as "ি হচ্ছে"), so `voice.py` now decodes with
`without_timestamps=True`; only the text is used. Bangla-script clips catch
8 of 10 emergencies. The five Banglish clips catch none: they are a Bangla
TTS voice reading romanised Latin text, which is how Banglish is written, not
how anyone speaks, so that row says more about the corpus than the model.
Every missed case was caught when the reference text was typed (15/15), which
is why the browser makes the patient review the transcript before analysis.

The corpus is synthetic speech. The numbers in that report are
synthetic-speech numbers and establish nothing about accuracy on human
Bangladeshi patient speech.
