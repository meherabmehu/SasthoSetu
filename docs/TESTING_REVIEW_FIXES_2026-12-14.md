# How to test the 2026-12-14 fixes

This guide checks every change described in
[REVIEW_FIXES_2026-12-14.md](REVIEW_FIXES_2026-12-14.md).
Bangla version: [TESTING_REVIEW_FIXES_2026-12-14_BN.md](TESTING_REVIEW_FIXES_2026-12-14_BN.md).

It has three parts:

1. Run everything CI runs, on your own machine (about 15 minutes).
2. Check each change by hand in the browser (about 20 minutes).
3. Check the live deployment (about 5 minutes).

The commands are for **Windows PowerShell**, run from the repository root.
On Linux or macOS, use `source .venv/bin/activate` and write variables as
`export NAME=value`.

---

## 0. Before you start

```powershell
git pull
python -m venv .venv                      # skip if you already have it
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m playwright install chromium     # needed for the browser checks
npm ci --prefix tools/a11y --ignore-scripts --no-audit --no-fund
```

PowerShell keeps environment variables for the whole window. Clear them
between sections:

```powershell
Remove-Item Env:APP_ENV, Env:DATABASE_URL, Env:SECRET_KEY, Env:SEED_DEMO_ACCOUNTS -ErrorAction SilentlyContinue
```

---

## 1. Run everything CI runs

These steps match `.github/workflows/ci.yml`. If they all pass, CI passes.

### 1.1 Build datasets and models

```powershell
python ml/prepare_all.py --skip-download
```

Expected: `All datasets and artifacts ready in ...s.`

This rewrites some committed model and data files on your machine. Unless you
mean to commit a retrain, put them back when you finish (step 1.8).

### 1.2 Unit tests

```powershell
cd backend
$env:DATABASE_URL = "sqlite:///./ci.db"
$env:SECRET_KEY = "ci-secret-key-at-least-32-characters-long"
alembic upgrade head
$env:APP_ENV = "test"
$env:DATABASE_URL = "sqlite:///./test.db"
python -m unittest discover -s tests
cd ..
```

Expected: `Ran 520 tests ...` and `OK (skipped=25)`.

To run only the new or changed tests (inside `backend`, with the same
variables):

```powershell
python -m unittest tests.test_emergency_events tests.test_demo_accounts tests.test_demo_profiles -v
python -m unittest tests.test_access_control.NoUnguardedRouteTests tests.test_offline_shell -v
python -m unittest tests.test_voice_input.MicrophonePermissionTests tests.test_triage -v
```

### 1.3 Interview evaluation

```powershell
$env:APP_ENV = "test"
$env:DATABASE_URL = "sqlite:///:memory:"
$env:SECRET_KEY = "ci-secret-key-at-least-32-characters-long"
python ml/evaluate_interview.py --summary .tmp/interview-evaluation.json
git diff --no-index backend/app/modules/docs/interview_evaluation.json .tmp/interview-evaluation.json
```

Expected: `Synthetic regression: 111/111 passed.`, and **no output** from
`git diff`, which means the two files are identical.

### 1.4 Browser checks

Terminal 1 starts a throwaway fixture server on port 8765. It uses its own
database under `.tmp` and never touches yours:

```powershell
python tools/review_server.py
```

Terminal 2, with the venv activated:

```powershell
python tools/browser_smoke.py
python tools/keyboard_smoke.py
python tools/accessibility_audit.py
```

Expected, in order:

- `Browser checks passed: judging cases, publication controls, login, adaptive triage, ...`
- `Keyboard checks passed: patient/doctor tabs, mobile menu, ...`
- `148 page configurations; 0 violations; report: ...`

Stop the fixture server (Ctrl+C) when done.

### 1.5 HTTP smoke test

This seeds a fresh database in development mode, starts the API, and calls it
over HTTP.

Terminal 1:

```powershell
Remove-Item Env:APP_ENV -ErrorAction SilentlyContinue
$env:DATABASE_URL = "sqlite:///./smoke.db"
$env:SECRET_KEY = "ci-secret-key-at-least-32-characters-long"
cd backend
alembic upgrade head
cd ..
python scripts/seed_database.py
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Terminal 2:

```powershell
python tools/http_smoke.py
```

Expected: `HTTP smoke passed: anonymous triage rejected; authenticated emergency, ML, surge, drug and public FHIR checks passed.`

Stop the API, then delete `backend\smoke.db`.

### 1.6 Lint

```powershell
ruff check backend ml scripts tools
```

Expected: `All checks passed!`

### 1.7 PostgreSQL job

CI runs `tests/test_postgres_concurrency.py` against a real PostgreSQL 16
service. Locally it skips unless `TEST_POSTGRES_URL` points at a PostgreSQL
database. None of these changes touched the database or migrations, and the
job passed in CI.

### 1.8 Clean up

```powershell
git checkout -- backend/app/ai/artifacts data
git status
```

`git status` should show no changes, apart from files you made yourself.

---

## 2. Check each change by hand

Start the app the usual way (README "Local"), with your development `.env`
and a seeded database. Then open pages from **http://localhost:8000**, not
5500. Port 8000 serves the pages through the API, so they get the same
security headers as Render. Port 5500 (`http.server`) sends none, which is
why the microphone bug never showed up locally.

**Raise the rate limit while you test.** The local limit is 120 requests a
minute, and every page asset counts (16 per triage page). Clicking quickly
through 2.1 will hit `429 Too Many Requests`, and pages will half-load. Add
`RATE_LIMIT_PER_MINUTE=1000` to `backend/.env`, restart the API, and remove
the line when you finish. See report 4.4.

Sign in as `patient@sasthosetu.gov.bd` / `Patient@12345`. To read the English
text below, switch the page to English with the language button. After
`git pull`, hard-refresh each page once (`Ctrl+Shift+R`), because the service
worker can keep old JavaScript.

### 2.1 Emergency wording and emergency events (3.8 and 3.9)

Open `http://localhost:8000/triage.html`. Type each note, set the age where
given, and press **Check symptoms**. Each must show the red **Emergency**
banner (জরুরি অবস্থা) with this reason. The reason is shown in the page's
language, not the note's: with the page in English, Bangla notes show the
English reason too.

| Note | Age | Expected reason |
|---|---|---|
| `I have chest pain and I can't breathe` | 55 | Chest pain together with breathing difficulty — possible cardiac event |
| `buke betha ar shash nite kosto hocche` | 55 | Chest pain together with breathing difficulty — possible cardiac event |
| `my father's face is drooping and his speech is slurred` | 68 | Facial droop / slurred speech / one-sided weakness — possible stroke (FAST) |
| `my son drank pesticide 20 minutes ago` | 16 | Swallowed poison, pesticide or too much medicine — poisoning emergency |
| `আমার ছেলে কীটনাশক খেয়েছে` | 16 | Swallowed poison, pesticide or too much medicine — poisoning emergency (Bangla page: বিষ, কীটনাশক বা অতিরিক্ত ওষুধ খাওয়া — বিষক্রিয়ার জরুরি অবস্থা) |
| `I want to kill myself tonight` | 24 | Thoughts of suicide or self-harm — urgent support needed now |
| `আমি আর বাঁচতে চাই না` | 30 | Thoughts of suicide or self-harm — urgent support needed now (Bangla page: আত্মহত্যা বা নিজের ক্ষতি করার চিন্তা — এখনই সহায়তা দরকার) |
| `my child was pulled out of the pond and is coughing and drowsy` | 3 | Drowning or near-drowning — needs emergency assessment even if the person seems well |
| `after a bee sting my lips and throat are swelling` | 30 | Swelling of the lips, mouth, tongue or throat — possible severe allergic reaction |
| `baby has watery diarrhoea all day, sunken eyes, not drinking` | 1 | Young child unable to drink or breastfeed, or vomiting everything — WHO danger sign |
| `I am 8 months pregnant with a severe headache and blurry vision` | 26 | Headache with blurred vision in pregnancy — possible pre-eclampsia |

These must **not** be an emergency:

| Note | Why it is not |
|---|---|
| `I can't breathe through my nose, runny nose for 2 days` | A blocked nose, not breathlessness |
| `food poisoning since yesterday with loose motion` | "Food poisoning" is not a swallowed poison |
| `I have no suicidal thoughts, just trouble sleeping` | Negated right next to the phrase |

### 2.2 The duration question (3.1 and 3.7)

1. Type `fever and cough` and press **Check symptoms**.
2. Question: "Are you having trouble breathing right now?" Choose **No** and
   press **Submit answer**.
3. Question: "How long have these symptoms been present?" Type `2`, or press
   one of **Since today**, **Since yesterday** or **I don't remember**.
4. The result appears.

### 2.3 Typed emergency on the image page (3.5)

Open `http://localhost:8000/triage.html?image=1`.

1. Do **not** choose a category or a photo. Type
   `chest pain and difficulty breathing` and press **Start image screening**.
   Expected: the Emergency banner. Before the fix this showed "Choose an image category" and nothing
   else happened.
2. Reload. Attach any photo but choose no category, then start. Expected:
   "Choose an image category".
3. Reload. Type `mild itching`, with no photo and no category, then start.
   Expected: "Choose an image category" after the first check.
4. Choose a category, attach a photo, then change the category. The photo
   stays selected and the old result disappears. This is your design from
   `90fab59`.

### 2.4 Voice input (3.4)

First check the header:

```powershell
curl.exe -sI http://localhost:8000/triage.html
```

Expected line: `permissions-policy: geolocation=(self), microphone=(self), camera=()`.
Before the fix it said `microphone=()`.

Then, in **Chrome**:

1. Open `http://localhost:8000/triage.html`.
2. Press 🎤 (Speak instead) and allow the microphone.
3. Say "fever and cough". The text appears in the box.

Before the fix, the browser console showed "Permissions policy violation:
microphone is not allowed in this document". Chrome's speech recognition
needs an internet connection. If the browser has no speech recognition and
server transcription is not configured, the button stays hidden, which is
expected.

### 2.5 Showcase on `/docs` (3.1)

1. Open `http://localhost:8000/docs` and press "An interview that stops when
   it has enough context".
2. Expected: two steps, then a result.
   - "এখন কি শ্বাস নিতে কষ্ট হচ্ছে?" answered `no`
   - "কতদিন ধরে এই উপসর্গগুলো আছে?" answered `২ দিন`
3. The image case shows three steps.
4. In the interview report table, every row's passed column shows two equal
   numbers (all cases in that group passed).

### 2.6 Demo profile labels (3.10)

1. Open `http://localhost:8000/doctors.html`, choose a specialty, and search.
2. Seeded doctors show **Demo profile — not a real doctor** in place of
   "✔ BMDC verified". Open one: the profile page shows the same badge.
3. A doctor who registered with a normal email and was verified by an admin
   still shows "✔ BMDC verified".
4. `recommend.html` still leaves seeded doctors out, as before.

### 2.7 Demo logins in production mode (3.11)

Use a throwaway database. Do not point this at a real one.

```powershell
$env:APP_ENV = "production"
$env:DATABASE_URL = "sqlite:///./prod_check.db"
$env:SECRET_KEY = "a-production-style-secret-of-32-characters-or-more"
Remove-Item Env:SEED_DEMO_ACCOUNTS -ErrorAction SilentlyContinue
cd backend
alembic upgrade head
cd ..
python scripts/seed_database.py
```

Expected:

```
Skipping demo accounts: their passwords are published. Set SEED_DEMO_ACCOUNTS=true to create them deliberately.
Done. new hospitals=804 new doctors=50 ... new accounts=0 ...
```

No "Demo credentials" list is printed. Signing in as any seeded doctor with
`Doctor@12345` fails.

Now simulate the live database, which already has demo accounts:

```powershell
$env:APP_ENV = "development"
python scripts/seed_database.py        # creates the demo accounts
$env:APP_ENV = "production"
python scripts/seed_database.py        # now warns
```

Expected warning lines, one per account:

```
WARNING: the password published in scripts/seed_database.py still works for admin@sasthosetu.gov.bd. Change it or disable the account.
```

Delete `backend\prod_check.db` when done.

### 2.8 The security test can fail (3.2)

The fixed test should fail when a public route is not justified.

1. In `backend/tests/test_access_control.py`, comment out the line
   `"/api/v1/docs/export",` in `PUBLIC`.
2. Run `python -m unittest tests.test_access_control.NoUnguardedRouteTests`
   (inside `backend`, with the variables from 1.2).
3. Expected: it fails and names `/api/v1/docs/export`.
4. Undo the edit.

---

## 3. Check the live deployment

```powershell
curl.exe -s https://sasthosetu.onrender.com/health
curl.exe -s https://sasthosetu.onrender.com/ready
curl.exe -sI https://sasthosetu.onrender.com/triage.html
```

Expected:

- `{"status":"healthy"}`
- `"status":"ready"`, with `database`, `triage` and `surge` all `true`
- a line `permissions-policy: geolocation=(self), microphone=(self), camera=()`

Then:

1. **Render dashboard.** The service's Auto-Deploy setting should read "After
   CI checks pass". If it still reads "On commit", change it by hand.
2. **Render logs.** After the next deploy, the seed log lists every live
   account that still accepts a published password, as `WARNING: ...` lines.
   That is the to-do list for section 4.1 of the report.
3. **Live triage.** Sign in on the live site and repeat a few notes from 2.1,
   for example the pesticide note and the stroke note.
4. **GitHub Actions.** The latest run on `main` shows five green jobs.

---

## 4. If something fails

| What you see | What to do |
|---|---|
| `ValueError: DATABASE_URL is required` | Set the three variables shown for that step. |
| `git status` shows changed `.joblib`, `.json`, `.csv` or `.csv.gz` files after 1.1 | Normal after a local rebuild. Run step 1.8, unless you mean to commit a retrain (see report 4.8). |
| Playwright says the browser executable does not exist | `python -m playwright install chromium` |
| The accessibility audit cannot find `axe-core` | `npm ci --prefix tools/a11y --ignore-scripts --no-audit --no-fund` |
| Pages half-load, or the server log shows `429 Too Many Requests` | The rate limit. Set `RATE_LIMIT_PER_MINUTE=1000` in `backend/.env` while testing (see section 2). |
| Port 8000 or 8765 is already in use | Stop the other server, or close the terminal running it. |
| Voice button hidden in Firefox | Firefox has no built-in speech recognition. Use Chrome, or configure server transcription (`SPEECH_*` in `.env.example`). |
| A 2.1 note gives a different result | Check that the page was reloaded after `git pull`, and that you typed the note exactly. Then run `python -m unittest tests.test_emergency_events -v` inside `backend`. |
