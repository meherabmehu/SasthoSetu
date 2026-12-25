# 🩺 SasthoSetu — স্বাস্থ্যসেতু

**AI-assisted health platform for Bangladesh.** Bilingual symptom triage, doctor
matching and booking, teleconsultation, cryptographically verifiable
prescriptions, hospital-capacity workflows, labs and pharmacies, sandbox payments, FHIR
R4 interoperability, and access channels for people without a smartphone.

---

## Live demo

**https://sasthosetu.onrender.com** — free-tier deployment (a cold start takes
about a minute after fifteen idle minutes).

| Role | Where | Credentials |
|---|---|---|
| Patient | `login.html`, the 🙋 door | `patient@sasthosetu.gov.bd` / `Patient@12345` |
| Clinician | `login.html`, the 🩺 door (or `doctor-login.html`) | `doctor@sasthosetu.gov.bd` / `Doctor@12345` |
| Administrator | `staff-portal.html` — deliberately unlinked from the public site | `admin@sasthosetu.gov.bd` / `Admin@12345` |

A clinician account can also be created from the login page; it stays limited
until an administrator verifies the BMDC number.

---

## Why this exists

Bangladesh has about 7.2 doctors per 10,000 people (WHO, 2023), and patients pay
79% of health spending themselves (World Bank, 2023).
Patients travel hours for advice that a safe triage answer could have replaced,
prescriptions are filled incorrectly at unregulated counters, and no unified
record follows a patient between facilities.

SasthoSetu addresses those three gaps directly, and is built so that the people
least served by existing apps — rural, offline, non-literate — are first-class
users rather than an afterthought.

---

## Current scope

This version is a **demo/sandbox**. Payments move no real money and no SMS/IVR
message is delivered; bed/OT capacity, forecasts, pharmacy stock/prices and
pharmacy verification badges are not verified live feeds. AI outputs are
care-navigation/screening aids, not diagnoses; an emergency needs immediate
local clinical care or Bangladesh's 999 service. See [About us](frontend/about.html) for our mission and prototype scope.
Shared patient records require explicit consent for verified treating doctors.
The TB artifact has been rebuilt under the pinned runtime and is available
alongside pneumonia screening.

See [implementation status](docs/IMPLEMENTATION_STATUS.md) for completed fixes,
local verification, new pages, migrations and externally blocked work. The seven
retrained imaging models use the grouped research evaluation linked below.
The main `ADMIN` console includes hospital directory management, ward and
staff-reported capacity workflows, pending doctor verification, and pharmacy/
lab provider registration and verification review. See the
[product overview](docs/PRODUCT_OVERVIEW.md) for prototype boundaries and data
labels.

## What works today

| Capability | Detail |
|---|---|
| **Bilingual triage** | Bangla, Banglish, English and code-switched input. Deterministic red-flag layer plus a calibrated ML classifier |
| **Smart questions** | Danger checks first, then every question whose answer could raise the urgency (found by trying the answers through the triage itself), then at most 5 questions chosen for this patient from the symptoms, age, measured temperature, duration and every answer so far, or up to 8 while the answers point to a serious illness such as dengue or typhoid. Questions fit the patient (no period or pregnancy question for a man), stay with the complaints they described, and each says why it is asked. The result names up to 3 likely causes with a rough chance and the reasons, in Bangla and English; answers can only raise urgency. Answers the note already gives ("7 times since morning", "fever comes and goes") count as answered. On 137 hand-written clinical vignettes the right cause is ranked first 95% of the time after the questions (78% from the note alone), and a named cause is right 99% of the time; every emergency is caught (`backend/app/modules/docs/smart_question_evaluation.json`, [details](docs/adaptive_symptom_interview.md#smart-questions)). Not yet clinician-reviewed |
| **Clinical safety** | 11 hard-coded red-flag rules that can only escalate, plus deterministic detection of emergencies described as events: poisoning or overdose, suicidal intent, drowning, anaphylaxis, and WHO danger signs in young children and pregnancy. Machine learning never lowers a severity a rule has raised |
| **Doctor matching** | Ranked by soonest availability, filtered to BMDC-verified doctors |
| **Consultations** | Notes, diagnosis, two-way messaging between patient and clinician; records become append-only once signed |
| **Prescriptions** | Multi-item, HMAC-signed, single-use dispensing, forgery and expiry detection |
| **Drug safety** | 152 Bangladeshi brand aliases over 73 generics, 81 curated interaction pairs, duplicate-therapy detection |
| **Hospital capacity** | Per-ward bed tracking, append-only history, emergency routing by availability then distance (demo/staff-reported unless verified) |
| **Surge forecasting** | 24/48/72-hour per-ward bed demand, holdout MAE ≈ 2.9 beds |
| **Surveillance** | District × disease anomaly detection for outbreak early warning |
| **Labs & pharmacies** | Ordering, results under patient consent, generic-matched prototype stock search; seeded pharmacy verification is simulated |
| **Payments** | Sandbox bKash, Nagad, Rocket and SSLCommerz adapters; idempotent, signature-verified and reconciled, with no real money movement |
| **Interoperability** | FHIR R4 resources and a per-patient `$everything` bundle |
| **Rural access** | SMS triage and IVR menu sandbox flows, plus offline CHW batch submission; no telecom delivery in this build |
| **Notifications** | Every booking, prescription and payment writes to a feed; unread count on every page |
| **Accounts** | Self-service password and profile changes; role-scoped sign-in doors for patients, clinicians and staff |
| **Web apps** | Patient, doctor and admin surfaces; installable PWA that works offline |

**Automated unit, API, PostgreSQL and browser checks.** Every red-flag rule is asserted in four phrasings —
natural Bangla, romanised Banglish, English, and English paraphrase.

---

## Quick start

**New to the project? Follow [docs/SETUP.md](docs/SETUP.md)** — a step-by-step
guide from clone to running, with troubleshooting. Once it is up,
[docs/TESTING-GUIDE.md](docs/TESTING-GUIDE.md) walks every feature in turn as
an admin, a doctor and a patient. To put it online, see
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

The condensed version:

### Docker (recommended)

```bash
cp .env.example .env
# set SECRET_KEY and POSTGRES_PASSWORD
docker compose up --build
```

Open http://localhost:8080. The first start builds the datasets and trains the
models, which takes a minute or two.

### Local

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

python ml/prepare_all.py                       # datasets + models (~90s)

cp backend/.env.example backend/.env           # defaults to SQLite, no edits needed
cd backend && alembic upgrade head && cd ..
python scripts/seed_database.py                # facilities, doctors, demo logins
python scripts/refresh_availability.py         # republish the booking window
python scripts/check_setup.py                  # verify the database is usable

cd backend && uvicorn app.main:app --reload    # terminal 1
```

In a second terminal, serve the frontend:

```bash
source .venv/bin/activate
cd frontend && python3 -m http.server 5500     # terminal 2
```

Open **http://localhost:5500**.

### Demo accounts

| Role | Email | Password |
|---|---|---|
| Admin | `admin@sasthosetu.gov.bd` | `Admin@12345` |
| Doctor | `doctor@sasthosetu.gov.bd` | `Doctor@12345` |
| Patient | `patient@sasthosetu.gov.bd` | `Patient@12345` |

These passwords are public, so the seed script creates the accounts only when
`APP_ENV` is `development` or `test`, and in the local Docker stack. On staging
or production they are created only if `SEED_DEMO_ACCOUNTS=true` is set
deliberately; never do that on a deployment with real patient data. Seeded
doctors and the demo doctor are fictional and are labelled "Demo profile"
wherever they are listed.

### Presentation prototype

Start an isolated demo database and both local servers without using the
database configured in `backend/.env`:

```bash
bash scripts/run_prototype_demo.sh
```

Open `http://127.0.0.1:5501/` for the public app overview, feature tour and
health news. Open `http://127.0.0.1:5501/about.html` for the project story
and `http://127.0.0.1:5501/index.html#contact` for enquiries. The demo uses seeded directory
records and synthetic stock, availability and business assumptions. The
pharmacy demo status is not proof of a current licence or live partner
verification. See [the product overview](docs/PRODUCT_OVERVIEW.md) for the
feature boundaries and data labels used in the presentation.

---

## Architecture

```
frontend/            Patient, doctor and admin web apps (vanilla ES modules, PWA)
backend/
  app/
    ai/              Lexicon, extraction, safety rules, model serving
    core/            Config, database, security, middleware
    fhir/            FHIR R4 resource mapping
    models/          SQLAlchemy models
    modules/         Feature modules (routes + service per domain)
    payments/        Gateway abstraction and adapters
    schemas/         Pydantic request and response models
  alembic/           Migrations
  tests/             automated tests
ml/                  Dataset generators, training, retraining
scripts/             Database seeding
docker/              Entrypoint and nginx configuration
docs/                Roadmap, API notes, model cards, testing guide, CI workflow
```

### Triage pipeline

```
raw note (bn / banglish / en / mixed)
   ↓  entity extraction  — lexicon of 59 symptoms, negation, duration, age
   ↓  red-flag check     — 11 deterministic rules, plus emergency events read from the note
   ↓  ML classification  — TF-IDF word + char n-grams + structured features
   ↓  safety override    — escalate only, never downgrade
   ↓  care pathway, specialty, confidence, bilingual disclaimer
```

Safety rules are deliberately rule-based rather than learned. They must be
auditable and must never regress silently between model versions.

---

## The AI layer

| Model | Task | Performance |
|---|---|---|
| Triage classifier | 5-level severity from free text | macro-F1 **0.9377**, emergency recall **1.0000**, 0 errors spanning ≥3 bands; leans to the more urgent level when unsure, so only **36** of 2,523 held-out cases are rated less urgent than their label (97 when taking the most likely level) |
| Condition ranker | Advisory ordering of 41 conditions from a symptom set (synthetic) | top-1 **0.932**, top-3 **0.998**; trained with missing and unrelated symptoms, top-3 **0.961** with one unrelated symptom added |
| Discovery ranker | Broad list of 85 diseases from free text (synthetic, research tier) | top-3 **0.93–0.95** on sentence wording never seen in training, in Bangla, Banglish, English and mixed text |
| Voice input | Bangla and Banglish speech to text, then the same interview | word error rate **0.38** on 33 synthetic clips; a danger-sign question asked first takes missed emergencies from **7 of 15** on the transcript alone to **0 of 15** |
| Image quality screen | Rejects dark, washed-out, low-contrast, blurred or pixelated uploads | catches **98%** of generated defects; **0.67%** false rejects on 1,500 clean skin photos from unseen collections |
| Skin condition classifier | Referral band from a photograph, 23 conditions | urgent recall **0.7427**, 18 of 583 urgent cases dismissed, trained on 15,557 DermNet images |
| Pigmented lesion classifier | Malignancy screen, dermatoscopic | Held-out referral recall **89.6%**, specificity **62.0%**, 7-class macro-F1 **0.65** (was 0.43); n=970, grouped split |
| Chest X-ray screen | Pneumonia screen from a film photograph | AUC **0.983** (was 0.872), pneumonia recall **0.995**, 2 of 390 missed (was 30); trained on 5,856 films |
| Viral rash screen | Mpox / chickenpox / measles from a photograph | Held-out referral recall **85.5%**, specificity **96.9%** (was 67.3%); n=153, grouped split |
| Tuberculosis screen | TB / pneumonia / COVID screen from a film | Held-out referral recall **88.6%**, specificity **83.1%**, 4-class macro-F1 **0.92**; n=2257, grouped split |
| Smartphone lesion screen | Malignancy screen for phone photographs | Held-out referral recall **87.2%**, specificity **35.0%**; n=318, grouped split |
| Verified viral rash screen | Mpox / cowpox / HFMD / measles / chickenpox | Held-out referral recall **98.3%**, specificity **49.1%** (was 18.9%); n=164, grouped split |
| Diabetic retinopathy screen | Sight-threatening retinopathy from a fundus photo | Held-out referral recall **91.4%**, specificity **71.7%** (was 53.3%); n=390, grouped split |
| Oral cancer screen | Carcinoma screen from a mouth photo | Held-out referral recall **90.3%**, specificity **93.1%**; n=1427, grouped split |
| Surge forecaster | 24/48/72h bed demand per ward | MAE **≈2.9 beds**, beats naive persistence at every horizon |
| Surveillance detector | District × disease outbreak anomalies | EWMA + robust z-score, 25/25 injected outbreaks detected |
| Drug interaction screen | Brand-aware pair checking | 81 curated pairs, 152 brand aliases |

**Added AI safety controls:** uploaded clinical images now pass blur, brightness,
contrast and uniformity checks before inference; triage responses expose
confidence band and low-confidence uncertainty metadata; external LLM endpoints
are hostname allowlisted, and phone, email, NID numbers plus names and addresses
written inside a sentence ("আমার নাম…", "amar nam…", "গ্রাম…", "house no…") are
masked before the call; the one LLM prompt is versioned and digest-pinned in
`app/ai/prompt_library.py`; project and approved-corpus evidence is retrieved
with local BM25 + LSA hybrid search ([benchmark](backend/app/modules/docs/retrieval_benchmark.json));
de-identified inference events are available to admins for 24-hour health
summaries. These controls improve safe operation but do not establish clinical
validation.

Since 2026-12-24 the image screens add 768 features from DINOv2-small, a frozen
pretrained vision model run on the CPU, to the 32 handcrafted measurements. Six
screens improved and were replaced; the smartphone-lesion, oral and DermNet
screens kept their earlier models because the new ones missed more positive
cases at the validation-chosen threshold ([image screens card](docs/model_cards/image_screens.md),
[what changed](docs/MODEL_RETRAINING_2026-12-24.md)). Methods, exclusions,
95% component-bootstrap intervals and source hashes are in
[the November retraining report](docs/MODEL_RETRAINING_2026-11-04.md).
Non-imaging scores retain their earlier evaluation. Historical imaging scores in
[AI_REPORT.md](docs/AI_REPORT.md) use different splits and are not directly comparable.

**Skin-tone audit.** The [updated audit](docs/model_cards/skin_tone_audit.md)
uses only PAD's frozen test partition. Types V and VI have no test cases;
small groups and missing tone labels prevent fairness or local-population claims.
Independent Bangladeshi cohorts remain necessary.

Full limitations are documented in `docs/model_cards/`. Triage labels and operational corpora still include generated data; imaging models use public collections.
**Clinical validation is required before real-world deployment**, and the model
cards say so explicitly.

### Optional: language model understanding

Real patients write "বুকটা যেন কেউ চেপে ধরছে", not the dictionary form
"বুকে ব্যথা". An optional LLM layer maps colloquial and dialect phrasing onto
the existing symptom vocabulary — and does nothing else. It returns symptom
identifiers only; urgency, condition and referral stay with the deterministic
rules.

The safety contract is enforced in code and covered by tests: the model can
only **add** symptoms, never remove one the rules matched, cannot invent an
identifier outside the vocabulary, and falls back silently when unreachable.

Free to enable with Groq, no credit card. See **[docs/LLM_SETUP.md](docs/LLM_SETUP.md)**.
Left unconfigured, every feature still works.

```bash
python scripts/set_llm_key.py gsk_your_key   # configure, one command
python scripts/check_llm.py                  # verify it works
```

### Learning loop

Clinician overrides feed retraining:

```bash
python ml/retrain_from_feedback.py --dry-run   # inspect first
python ml/retrain_from_feedback.py
```

Corrections enter only the training split. A retrained model is promoted only
if macro-F1 holds within tolerance **and** emergency recall does not fall at
all; otherwise the previous corpus and model are restored.

---

## Rural access

| Channel | For | Endpoint |
|---|---|---|
| SMS | Feature phones | `POST /api/v1/rural/sms/triage` |
| IVR | Non-literate callers | `GET /api/v1/rural/ivr/menu`, `POST /api/v1/rural/ivr/select` |
| CHW batch | Offline home visits | `POST /api/v1/rural/chw/batch` |
| Offline PWA | Intermittent data | Service worker with a queued write replay |

SMS replies are composed against the 160-character limit — Bangla in UCS-2 gets
70 per segment, and a reply that fragments may not arrive intact.

---

## Testing

Install `requirements-dev.txt` first. Browser and PostgreSQL instructions are in
[the implementation notes](docs/IMPLEMENTATION_STATUS.md).

```bash
cd backend
APP_ENV=test DATABASE_URL=sqlite:///./test.db \
  SECRET_KEY=test-secret-key-at-least-32-characters-long \
  python -m unittest discover -s tests -v
```

```bash
ruff check backend ml scripts tools
```

CI (`.github/workflows/ci.yml`) lints, builds the datasets, trains the models, runs migrations,
runs the suite, then boots a real server and asserts that Bangla chest pain with
breathlessness returns `EMERGENCY` over HTTP.

---

## Security

- bcrypt password hashing; JWT bearer sessions
- Role and resource-ownership checks on every protected endpoint
- HMAC-signed prescriptions; any edit invalidates the signature
- Per-client rate limiting, security headers, request correlation IDs
- Errors never leak stack traces or filesystem paths
- Patient consent gates lab results reaching a clinician
- Containers run unprivileged

---

## API

Interactive documentation at `/docs` once running. APIs across triage,
appointments, consultations, prescriptions, hospitals, labs, pharmacies,
payments, FHIR, rural access and administration.

See `docs/API.md` for the AI and clinical surface, and `docs/BANGLAMED_AI.md`
for how each model works. The platform combines generated triage/operational data with public real
imaging and directory datasets; `docs/REAL_DATA.md` sets out what real data each component
needs and which public Bangladeshi sources were verified as usable.

---

## Roadmap

`docs/project-roadmap.md` tracks phase status and what remains.

---

## Licence

MIT
