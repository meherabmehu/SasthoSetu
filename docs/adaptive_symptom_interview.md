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

## Doctor-style history

After the danger checks, the interview takes a short history the way a
doctor would, from reviewed templates in `backend/app/ai/history_taking.py`.
No question is written by an LLM.

| Order | Questions | Rule |
|---|---|---|
| 1 Danger | red-flag and danger questions (priority ≥ 112) | Asked first and never cut by the cap. A "yes" ends the interview as an emergency. A question that would complete a danger combination counts as one: sweating with chest pain, a stiff neck with headache and fever, and "does it spread" once the chest pain is pressure-like. |
| 2 Basics | age, how long, sex and pregnancy when they matter | Skipped when the form, the note or an earlier answer gave it. Sex is asked only when it decides the pregnancy question: ages 12–50 or unknown, and the note has not said "pregnant". Pregnancy is asked only of women aged 12–50 (or of unknown age). A note that says "pregnant" (not "not pregnant") counts for the pregnancy danger rules. |
| 3 Complaint | the template's first three points | For example, chest pain: where, what it feels like, does it spread. A point the note already told is skipped and the next point moves up. |
| 4 Severity and course | how bad; better, same or worse | Once per interview. Severity keeps a place even when two complaints share the 8 questions; course is asked when there is room. |
| 5 Complaint, continued | the template's remaining points, then knowledge-base discriminators | As space allows. |
| 6 Background | long-term illness, regular medicines | When age ≥ 40, pregnant, or the complaint calls for it (chest pain, breathing, dizziness, weakness). |

At most **8** non-danger questions are asked. Symptoms the patient already
confirmed with a chip do not use up a question. Every choice question has a
"Not sure" answer, which counts as answered. The page asks again with a short
hint when an age or number of months cannot be read. Ages are read from "35", "৩৫",
"35 bochor" or "6 mash" (an infant). "2 bochor 6 mash" is read as 2 years, and a
negative age is refused.

### A page at a time on the web

Asked one by one, the history took 9 screens (up to 11). The web page now asks
it a page at a time (`grouped: true` on `/triage/follow-up`):

1. Danger signs, with "None of these" / "এগুলোর কোনোটিই নয়", which answers No
   to all of them. Any "Yes" ends the interview as an emergency.
2. Age, how long and sex.
3. The complaint itself: pregnancy when relevant, its key points, severity and
   course.

A page is the run of questions the one-at-a-time engine would ask next. It is
found by running the engine ahead with "No" for yes/no checks and "Not sure"
for the rest, until the stage changes. The engine still decides every question
and its order, so the rules above are unchanged. Real answers are applied when
the page comes back, so a question they open arrives as one short extra page.
For example, pregnancy follows a "female" answer. The page shows "Step 2 of about 3" / "ধাপ ২ /
আনুমানিক ৩", marks any unanswered question, and says "See my result" /
"ফলাফল দেখুন" on what should be the last page. SMS, IVR and CHW visits, and
clients that do not send `grouped`, still get one question per response.

There are 15 templates: fever, headache, chest pain, abdominal pain, cough,
breathing difficulty, diarrhoea/vomiting, urinary symptoms, back/joint pain,
rash/itching, dizziness, sore throat, eye problems, weakness/fatigue and
pregnancy. When two complaints are present the most acute template goes
first and shared points are asked once. A complaint the patient wrote comes
before one an answer opened: a "yes" to fever during a urinary history adds
the fever points after the urinary ones.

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
| Tiredness with heavy periods or black, tarry stools | At least a GP visit, today in person |
| Dizziness with fainting | At least a GP visit, today in person |

The triage response carries `history` (each question and answer in Bangla
and English, for the reviewing doctor) and `history_findings` (the rules
above that fired).

The Bangla wording is short and plain but has **not yet been reviewed by a
Bangla-speaking clinician**. That review is needed before clinical use.

### Synthetic history evaluation

`python ml/generate_history_interview_dataset.py` writes 1,268 synthetic cases
to `data/triage/history_interview_cases.csv.gz`: every template × Bangla,
Banglish, English and mixed notes × child, adult and older patients × female
and male × benign, worsening and red-flag answers, plus 340 cases with two
complaints together (fever with headache or cough, chest pain with fever,
abdominal pain with vomiting, headache with dizziness). Each case lists the points
a doctor would expect to be asked and the lowest acceptable result, taken
from the rules above. `python ml/evaluate_history_interview.py` runs every
case through the real engine and writes
`backend/app/modules/docs/history_interview_evaluation.json`; CI regenerates
both and fails on any difference.

| Measure (1,268 synthetic cases) | Result |
|---|---|
| Essential points asked (age, sex when relevant, the template's first three) | 100% |
| The case's own finding fired (for example kidney infection, TB test) | 100% |
| Danger questions asked before any other question | 100% |
| Cap of 8 respected; no question repeated | 100% |
| Red-flag answers ending as an emergency | 100% |
| Urgency floors firing for their own reason ("severe"/"worse", coughing blood, kidney infection, sores with a rash, unable to swallow) | 100% |
| Benign answers wrongly ending as an emergency | 0% |
| Answers lowering the result below the note alone | 0% |
| Median non-danger questions | 8 |
| Pages on the web (median, most) | 3, 4 |
| Paged result at least as urgent as one at a time, with the same findings | 100% |

Building the evaluation and walking the browser found and fixed five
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
