# SasthoSetu — AIBC 2026 Submission Pack

Use this document as the source of truth for form fields, pitch copy, demo
links, and judge questions. Replace only the bracketed team details before
submission. Do not add clinical-validation, live-payment, live-SMS/IVR,
live-bed-capacity, or user-impact claims that are not evidenced here.

## Submission snapshot

| Field | Submission answer |
|---|---|
| Project name | SasthoSetu (স্বাস্থ্যসেতু) |
| One-line pitch | A Bangladesh-first, AI-assisted care-navigation platform that turns a symptom described in Bangla, Banglish, or English into a safe, explainable next step and a verified-care handoff. |
| Track | Team-Built Product |
| Domain | HealthSphere AI / CareAnywhere |
| Product stage | Deployed functional prototype / sandbox |
| Live demo | https://sasthosetu.onrender.com |
| Judge walkthrough and engineering evidence | https://sasthosetu.onrender.com/docs |
| Source repository | https://github.com/meherabmehu/SasthoSetu |
| Demo video | `artifacts/aibc-video/SasthoSetu_AIBC_2026_180s_sync.mp4` |
| Team | [Add team name, members, roles, school/organisation, email, country] |
| Geography | Bangladesh |

## 30-word description

SasthoSetu helps Bangladeshi patients navigate the first care decision safely:
describe symptoms in Bangla, Banglish, or English; receive an explainable care
pathway; and move to verified clinical workflows.

## 75-word description

SasthoSetu is a Bangladesh-first, AI-assisted care-navigation platform for the
moment when a person is unsure whether to self-care, contact a clinician, or
seek emergency help. It accepts Bangla, Banglish, and English symptom input,
then combines constrained language processing, deterministic emergency rules,
calibrated ML, and WHO-grounded retrieval to recommend a transparent next
step. It connects that decision to verified doctors, booking, consented records,
signed prescriptions, and low-bandwidth access surfaces. It is decision support,
not autonomous diagnosis.

## Problem statement

For many Bangladeshis, the most difficult health decision happens before they
reach a facility. A person with chest pain, fever, breathing difficulty, or a
new concerning symptom may be far from a clinician, navigating flooded travel
routes, low connectivity, unfamiliar medical language, and fragmented care.
The result is often delay, false reassurance, or an unnecessary journey.

Existing health apps frequently assume English fluency, stable broadband, and
urban access. SasthoSetu focuses on the first decision: **what is the safest
next care step now?** It does not pretend to replace a clinician. Instead, it
helps a person understand whether to self-care, contact a clinician, or seek
emergency help—and makes the handoff practical.

## Solution

SasthoSetu provides a Bangla-first care-navigation journey:

1. A patient writes or speaks symptoms in Bangla, Banglish, or English.
   A single image intake accepts skin, chest X-ray, retina and oral images
   with an optional note about other symptoms.
2. The system normalises the input while protecting obvious identifiers.
3. Deterministic red-flag rules check for emergency risk. When more context
   could change the assessment, the interview asks one relevant question and
   reevaluates after the answer.
4. ML confidence and WHO source retrieval support an explainable result.
5. The patient sees a clear pathway, reason, evidence cards, and a handoff to
   emergency discovery or verified doctor matching.

The broader deployed prototype also includes appointment workflows,
consent-controlled records, signed prescriptions, drug-interaction checks,
laboratory and pharmacy journeys, hospital operations tools, interoperability,
and low-bandwidth access scaffolding.

## Why this is different

SasthoSetu is not a generic health chatbot and does not let a language model
make the final safety decision. Its central technical promise is simple:

> A deterministic emergency rule may escalate a case; no later LLM or ML score
> may downgrade that escalation.

That makes the system more auditable and appropriate for early care navigation.
Language AI has a constrained role, ML has a bounded confidence role, RAG has
an evidence-retrieval role, and clinicians remain central to care.

## AI-native approach

### 1. Constrained language AI

An optional LLM layer handles colloquial Bangla, Banglish, English, and
code-switched symptom descriptions. It redacts obvious phone/email identifiers
before external processing and maps text only to a closed symptom vocabulary.
It cannot invent conditions, prescribe treatment, or decide urgency. If it is
unavailable, the deterministic pathway still works.

### 2. Deterministic safety graph

The care journey is implemented as a directed safety pathway: input → symptom
extraction → red flags → triage → evidence → clinician handoff. Eleven
deterministic red-flag rules are escalation-only. This is the safety boundary
for cases such as chest pain with breathing difficulty.

### 3. Calibrated ML

The triage model uses TF-IDF word and character n-grams plus structured
features. The deployed evaluation card reads the versioned metric artifact.
ML supports the assessment with bounded severity or ranking information.
Deterministic safety rules govern emergency escalation.

### 4. Evidence retrieval

The system selects reference cards from a curated clinical source catalog using
symptom and safety triggers. The cards link to WHO and other primary guidance
for clinician review. The current showcase runs the local symptom engine,
safety rules, ML and source selection, with the optional LLM disabled.

### 5. Human oversight and monitoring

Verified clinicians review workflows; consent gates access to patient records;
prescriptions are HMAC-signed; and de-identified inference telemetry records
model version, confidence state, latency, and fallback information. Only
verified-doctor reviews are eligible for the retraining workflow.

## Demonstrable product capabilities

| Capability | What can honestly be shown |
|---|---|
| Multilingual triage | Bangla, Banglish, English, and mixed input; emergency safety escalation; bilingual explanation |
| Doctor handoff | BMDC-verified doctor matching, availability-oriented booking workflow |
| Records and consent | Explicit patient-controlled sharing for verified treating doctors |
| Prescriptions | Signed, single-use prescription verification and dispensing safeguards |
| Medication safety | Bangladesh brand-to-generic mapping, duplicate therapy, and curated interaction checks |
| Hospital workflow | Per-ward capacity tracking, historical workflow, emergency routing logic; not a verified live occupancy feed |
| Public-health workflow | Historical dengue data and anomaly workflow; not a real-time official alert service |
| Rural access | Offline PWA and sandbox SMS/IVR/CHW flows; no live telecom delivery |
| Payments | Sandbox bKash, Nagad, Rocket, and SSLCommerz adapter flows; no real money movement |
| Interoperability | FHIR R4 resource mapping and patient `$everything` bundle |

## Data and responsible-AI statement

SasthoSetu distinguishes public/reference data, generated prototype data, and
data that still requires a partner agreement. This is deliberate: a public URL
is not automatically permission to train or deploy a clinical model.

Integrated lawful sources include CC BY Bangladesh dengue estimates (8,768
division-day rows for 2022–2024) and real facility/directory sources where
licensing and provenance permit. The project also documents sources it located
but deliberately excluded because labels, text quality, patient grouping,
licence, or clinical validation were insufficient.

The key missing evidence is clinician-labelled Bangla symptom text linked to a
clear urgency decision. The next step is a governed, consented partner pilot
with de-identification, clinician review, and predeclared safety thresholds.
No fabricated local patient outcomes are claimed.

## Evidence and evaluation

Use this wording carefully:

- The [versioned triage artifact](../backend/app/ai/artifacts/triage_metrics.json)
  reports macro F1 **0.9464**, emergency recall **1.0000**, and **100**
  predictions below the reference urgency in **2,523** held-out offline
  examples. The urgency labels are rule-derived and the text is primarily
  synthetic. The results measure agreement with the benchmark.
- The system has automated unit, API, browser, SQLite, and PostgreSQL checks.
- The versioned synthetic interview report records question counts and urgent
  misses by input and language. Its voice cases use transcripts, and its image
  case checks intake and follow-up. Reproduce it with
  `python ml/evaluate_interview.py`.
- The repository documents **393 tests, 386 passed, 7 skipped** for the cited
  imaging-retraining verification run; separate checks cover safety, consent,
  payments, migrations, concurrency, and browser flows.
- These are engineering and offline evaluation results—not clinical validation,
  real-world outcome evidence, or a guarantee of safety in Bangladesh.

## Pilot and impact plan

The first defensible pilot is a supervised usability and clinician-review study
with 10–20 consented adults or simulated-vignette users and at least two
verified clinicians. It will measure:

1. Care-pathway completion without facilitator help.
2. Time from symptom submission to referral or booking action.
3. Clinician agreement with the proposed urgency band.
4. Emergency false negatives, reviewed one by one.
5. Bangla/Banglish comprehension, trust, and usability.

This approach prioritises learning safely over claiming impact before evidence
exists.

### Pilot evidence to collect

Use simulated cases without patient identifiers. Have two clinicians independently
choose the expected urgency and next step before either sees the system output.
Record disagreement and how it was resolved. Keep these cases out of training
and use them across Bangla, Banglish and English, with actual microphone trials
and image intake scored separately from text transcripts.

Record the following with the release revision, sample sizes and trial conditions.

| Measure | Report |
| --- | --- |
| Emergency cases missed | Missed emergencies out of all clinician-labelled emergencies |
| Unnecessary escalation | Emergency dispositions out of all clinician-labelled non-emergencies |
| Follow-up burden | Median number of questions and any repeated questions |
| Comprehension | Participants who can state the next step without help out of all participants |
| Time to act | Median time from first input to the participant identifying the next action |

Run the first buyer conversations with outpatient clinic managers. Ask who
handles incoming symptom calls, where referrals get delayed, who approves a
pilot, and what measurable outcome would justify paying. Record the buyer role,
workflow, objections and next step. Treat pricing and adoption as hypotheses
until a buyer provides evidence. For an overseas pilot, identify who would
verify the local emergency routes, language and clinician directory before use.

Use this record for each review case. Keep the reviewer inputs hidden from the
system and store the completed records in the study workspace.

| Case ID and channel | Expected next step, reviewer 1 | Expected next step, reviewer 2 | Agreed next step | System next step | Questions asked | Issue or suggested change |
| --- | --- | --- | --- | --- | --- | --- |
| | | | | | | |

## Feasibility and scale

The prototype is deployed as a containerised web service on Render in
Singapore, with health/readiness endpoints, migrations, seeded reference data,
role-based access, rate limiting, security headers, and CI. It can run as one
service with a managed PostgreSQL database. The architecture supports a phased
B2B2C model: free patient safety navigation; subscription workflows for
clinics, NGOs, telemedicine providers, and health organisations that need
verified care coordination, consent, auditability, and interoperability.

The scalable insight is not “AI diagnosis everywhere.” It is a reusable,
localised care-navigation safety layer for low-resource contexts where language,
connectivity, distance, and trust shape the first care decision.

## Demo walkthrough for judges

1. Open **Try a judging case** at https://sasthosetu.onrender.com/docs once
   the release is deployed and the showcase window is open.
2. Run the routine Bangla example. Show the single follow-up question, answer
   and result. Open the follow-up escalation example to compare the same
   starting symptoms when the answer about breathing difficulty is yes.
3. Run the urgent example. Show the skipped interview, the safety flag,
   WHO reference cards and the handoff.
4. Run the image intake example. Show how an X-ray category and a separate
   symptom contribute to the questions. The example evaluates the interview.
   Use the signed-in image flow and an approved sample to demonstrate inference.
5. Open the evaluation card and the feature inventory. Explain the offline
   benchmark, sandbox integrations and the planned clinician review.

### Three minute judging rehearsal

| Time | What to show |
| --- | --- |
| 0:00 to 0:30 | A person unsure whom to contact after symptoms start. Introduce the first care decision. |
| 0:30 to 1:30 | Run one Bangla judging case from input to follow-up to a care handoff. Use the urgent case as a brief second branch. |
| 1:30 to 2:15 | Trace the case through symptom normalisation, safety rules, ML ranking and curated evidence. Show the versioned offline result and its scope. |
| 2:15 to 3:00 | Name the first clinic buyer, the pilot outcome to measure and the ask for a clinical partner. |

Rehearse with the links and existing judge accounts from the actual submission.
From a fresh browser and a mobile connection, check public documentation,
the synthetic trial, the listed clinician handoff and the submitted video link.
Use several browsers in a controlled staging rehearsal to record response times
and any 429 or 5xx responses. Keep a recording of the same tested revision for a
slow connection. Record the official track, group and reporting time separately
once the organizer confirms them.

## Short spoken closing

SasthoSetu is built around a modest but urgent promise: when someone is unsure
what to do about a symptom, the system should help them reach appropriate care
sooner without pretending to replace clinical judgment. We are building the
language, safety, evidence, and handoff layer needed to make that possible in
Bangladesh and, eventually, in other low-resource settings.

## Form-field quick answers

### Innovation

Our innovation is the safety architecture, not merely a chatbot interface. We
combine Bangla-first language normalisation, an escalation-only deterministic
safety graph, calibrated ML confidence, WHO-grounded RAG, and verified clinical
handoff. Each AI component has a constrained role, and no probabilistic layer
can lower a deterministic emergency escalation.

### Technical implementation

The product uses a vanilla-JavaScript PWA frontend, a FastAPI/SQLAlchemy
backend, PostgreSQL or SQLite for development, Docker deployment, FHIR R4
mapping, role-based access, JWT authentication, consent controls, HMAC-signed
prescriptions, automated tests, and CI. AI services combine lexical extraction,
rule evaluation, scikit-learn classifiers, optional constrained LLM mapping,
and curated WHO retrieval.

### Responsible AI

SasthoSetu does not market itself as an autonomous diagnostic tool. Emergency
rules escalate only; LLM/ML outputs cannot reverse them. It redacts obvious
identifiers before optional external LLM use, limits the LLM to a closed
vocabulary, provides evidence cards instead of generated treatment advice,
uses explicit consent for record sharing, records de-identified inference
telemetry, and keeps clinical validation as a required next step.

### Why now

Bangladesh has language, access, and continuity barriers that are especially
painful at the first point of care. AI can now reduce friction in understanding
symptom descriptions and routing people to care, but only when it is bounded
by deterministic safety rules, evidence, privacy, and clinician oversight.

### What support is needed

We need clinical and institutional partners for a consented usability study,
clinician-labelled Bangla symptom data, verified facility/bed feeds, and
production payment/telecom integrations. The project is technically ready for
that collaboration, but will not claim that those external connections already
exist.

## Attachments to include

- Live demo: https://sasthosetu.onrender.com
- Source repository: https://github.com/meherabmehu/SasthoSetu
- Final 180-second video: `artifacts/aibc-video/SasthoSetu_AIBC_2026_180s_sync.mp4`
- AI design: `docs/AI_NATIVE_ARCHITECTURE.md`
- Data evidence: `docs/DATA_ACQUISITION_AUDIT_2026-11-18.md`
- Pilot protocol: `docs/CLINICAL_PILOT_PROTOCOL.md`
- Model cards and evaluation: `docs/model_cards/` and `docs/AI_REPORT.md`
- Deployment/operations: `docs/DEPLOYMENT.md` and `docs/UPTIME_MONITORING.md`

