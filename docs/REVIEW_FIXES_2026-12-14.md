# Review fixes — 2026-12-14

Prepared by Arif (GitHub `arifshekhk8`) for Meherab.

This explains every change pushed to `main` on 14 December 2026: what was
wrong, why, what changed, and which test now protects it. To check the
changes yourself, follow
[TESTING_REVIEW_FIXES_2026-12-14.md](TESTING_REVIEW_FIXES_2026-12-14.md)
(Bangla: [TESTING_REVIEW_FIXES_2026-12-14_BN.md](TESTING_REVIEW_FIXES_2026-12-14_BN.md)).

- Starting point: `f2c9e20` ("Prioritize hydration and require distinguishing
  evidence for fever results").
- Changes: 13 commits, `facba20` to `03b61da`.
- Result: CI run
  [49159095879](https://github.com/meherabmehu/SasthoSetu/actions/runs/49159095879)
  passed all five jobs. That is the first fully green run since 2026-11-20.
- Unit tests: 502 before, 520 now (25 skipped, the same as before).

---

## 1. Summary

| # | Problem found | Status |
|---|---|---|
| 1 | Interview evaluation fell from 111/111 to 73/111, but `/docs` still showed 111/111 | Fixed |
| 2 | The unguarded-route security test was checking almost nothing | Fixed |
| 3 | Offline page test failed on the video recording pages | Fixed |
| 4 | Voice input was blocked in production by our own security header | Fixed |
| 5 | Typed emergencies were blocked on the image page without a category | Fixed |
| 6 | Accessibility: heading level skipped in the triage history | Fixed |
| 7 | Browser checks had not run since 12 December | Fixed |
| 8 | "I can't breathe" and "his speech is slurred" did not reach Emergency | Fixed |
| 9 | Poisoning, suicidal intent, drowning, anaphylaxis and WHO danger signs had no rule | Fixed (new layer) |
| 10 | Fictional doctors were shown as "BMDC verified" | Fixed |
| 11 | Demo logins with published passwords were created in production | Fixed for new data; live passwords still need changing (section 4) |
| 12 | Render deployed every push even when CI failed | Fixed in `render.yaml`; please confirm in the Render dashboard |
| 13 | The CI interview-evaluation step could not start | Fixed |
| 14 | The rate limiter counts every page asset and may throttle the live site | Open, see 4.4 |

---

## 2. Why CI was red, and what that hid

Between 2026-11-20 and 2026-12-13, 27 pushes to `main` failed CI.

- **Test job.** Two small unit failures stopped it before the interview
  evaluation step, so that step never ran.
- **Browser job.** It stopped at its first step, so the keyboard and
  accessibility checks never ran.
- **Smoke test job.** It needs the Test job to pass, so it never started.

`render.yaml` had `autoDeployTrigger: commit`, so every one of those pushes
still went live. The two visible failures looked like housekeeping. Behind
them were a 38-case interview regression, a blocked microphone, and an image
form that held back typed emergencies. No test reported any of these.

---

## 3. Changes, one per commit

### 3.1 `facba20` — Answer the duration question in the interview evaluation

- **Problem.** `ml/evaluate_interview.py` dropped from 111 to 73 passing cases.
  The public `/docs` page still showed 111/111.
- **Cause.** Commit `87dde30` deliberately made the interview ask "How long
  have these symptoms been present?" after the first check on a routine note.
  The unit tests were updated, but the synthetic evaluation and the showcase
  cases in `backend/app/modules/docs/evidence.py` were not. The showcase
  "An interview that stops when it has enough context" ended on an unanswered
  question. A bisect confirmed `87dde30` as the first commit with 73/111.
- **Change.** The evaluation answers the duration question in each language
  (`2 days`, `২ দিন`, `2 din`). The showcase cases answer it too.
  `interview_evaluation.json` was regenerated. It is back to 111/111, and the
  image showcase now takes 3 questions instead of 2.
- **Your design is unchanged.** Only the evaluation and showcase data were
  updated.
- **Covered by.** The CI step "Evaluate synthetic adaptive interview cases".

### 3.2 `b684452` — Check every API route in the unguarded-route test

- **Problem.** `test_every_route_is_guarded_or_deliberately_public` failed on
  `/docs.html`, but it was also blind.
- **Cause.** In FastAPI 0.137, `include_router()` no longer copies routes
  into `app.routes`. Each router becomes one `_IncludedRouter` wrapper with
  an empty path. The test walked `app.routes` only, so it saw `/health`,
  `/docs`, `/docs.html` and FastAPI's own documentation routes, and none of
  the `/api/v1` routes.
- **Change.**
  - The test expands included routers through `effective_route_contexts()`,
    so it now checks all 157 routes.
  - It fails if it cannot see `/api/v1/auth/login` and
    `/api/v1/admin/users`, so it cannot go blind again.
- **Result.** Ten routes take no user. Each is public on purpose and is now
  listed with a reason:
  - `/ready`
  - `/api/v1/auth/forgot-password`, `reset-password`, `verify-email` and
    `refresh`, which all need a single-use token
  - `/api/v1/auth/register-doctor`, which stays unverified until an admin
    checks the BMDC number
  - `/docs.html` and `/api/v1/docs/public`, `/export` and `/cases/{case_id}`,
    which all return 404 unless the documentation is published
- **No real security hole was found.**

### 3.3 `9304826` — Leave video recording scenes out of the offline page check

- **Problem.** `test_every_page_is_available_offline` failed on the 15
  `aibc-*.html` pages.
- **Cause.** These are fixed-size capture scenes for the submission video.
  No page links to them. `tools/accessibility_audit.py` already excludes them.
- **Change.** The offline test excludes them in the same way, and still fails
  for any real page missing from `SHELL_ASSETS`. They were not added to the
  service worker, because every patient's phone would then download pages
  they never open.

### 3.4 `aeb8712` — Allow the microphone for voice input

- **Problem.** Voice input did not work on the Render deployment. The browser
  showed "Permissions policy violation: microphone is not allowed in this
  document".
- **Cause.** `SECURITY_HEADERS` in `backend/app/core/middleware.py` sent
  `Permissions-Policy: geolocation=(self), microphone=(), camera=()` on every
  response. `microphone=()` blocks the microphone on every page the API
  serves. After `87dde30` replaced the voice file upload with recording, there
  was no voice path left.
- **Why it was not noticed.** Locally the pages are usually served by
  `python -m http.server` on port 5500, which does not send this header.
- **Change.** `microphone=(self)` in the middleware and in `vercel.json`.
  The camera stays off: images use a file input, which does not need it.
- **Covered by.** `MicrophonePermissionTests` in
  `backend/tests/test_voice_input.py`.
- **Live check.** Already confirmed: the live site now sends
  `microphone=(self)`.

### 3.5 `91688d4` — Let typed symptoms through on the image page without a category

- **Problem.** On `triage.html?image=1`, typing "chest pain and difficulty
  breathing" without choosing a category showed "Choose an image category".
  Nothing was sent, and no emergency advice appeared.
- **Cause.** `c0587f2` changed the check from `if (!imageKind && !text)` to
  `if (!imageKind)`. It was probably meant to stop a photo being sent with no
  category, but it also blocked typed symptoms.
- **Change.**
  - A category is required only when a photo is attached, or when nothing was
    entered.
  - An empty category is sent as `null` rather than `''`, because the API's
    `Literal[...] | None` rejects `''`.
  - A non-urgent note with no photo and no category asks for the category.
- **Covered by.** `tools/browser_smoke.py`: the emergency on
  `triage.html?image=1`.

### 3.6 `95e248c` — Fix the heading level in the triage history list

- **Problem.** The accessibility audit reported `heading-order` on the triage
  page and on all four image pages.
- **Cause.** Each previous check was an `<h4>` directly under the `<h2>`
  "Previous checks". The audit sees this whenever the account has history,
  which it always does in CI after the smoke test runs.
- **Change.** `<h3 class="heading-sm">`. It renders at the same size.

### 3.7 `8758510` — Update the browser checks for the current triage page

`tools/browser_smoke.py` had stopped at `#voiceUpload`, which `87dde30`
removed. Changes:

- **Voice.** Tested through the 🎤 button. Chromium's fake microphone records
  and a fixture transcribes. The step runs in its own browser context, with
  speech recognition removed so the recording path is used, and with the
  service worker blocked. The worker forwards API `GET` requests itself, so
  page-level fixtures never see them.
- **Duration question.** Routine notes now answer it, using both the text box
  and the one-tap buttons.
- **Image flows.** They answer their question instead of clicking the removed
  "Skip to results" button.
- **Changing the image category** keeps the photo, as `90fab59` designed, and
  clears the old result.
- **Session request.** It is matched by path, because it now carries
  `?interview=...`.

### 3.8 `f2e35f4` — Recognise everyday wording for breathlessness and stroke

- **Problem.**

  | Note | Old result |
  |---|---|
  | "I have chest pain and I can't breathe" | SPECIALIST |
  | "I cannot breathe" | TELECONSULT |
  | "my father's face is drooping and his speech is slurred" | TELECONSULT |
  | "he is slurring his words" | TELECONSULT |

- **Cause.** The red-flag rules read only the symptoms the lexicon extracts.
  `normalize()` turns "can't" into "can t", so "cant breathe properly" never
  matched. The stroke entries had only one word order.
- **Change, in `lexicon_symptoms.py`:**
  - `shortness_of_breath`: can't / cant / cannot / can not / unable to /
    not able to breathe, gasping for air or breath, struggling for breath,
    and the Banglish spellings `shash nite kosto` and `shas nite kosto`
  - `facial_droop`: facial droop, face droop, face drooping, face is
    drooping, drooping face, face drooped, face has drooped, face has fallen
  - `slurred_speech`: slurred, slurring, words are slurred
  - `one_sided_numbness`: weakness on one side, weak on one side, one sided
    weakness
- **Blocked nose.** Matching is by substring and the more urgent symptom wins
  an overlap. That would turn "I can't breathe through my nose" into
  respiratory distress, and the Bangla form "নাক দিয়ে শ্বাস নিতে পারছি না"
  already did. `extraction.py` now has `_NASAL_BREATHING`: a breathing match
  inside "breathe through the nose", in any of the three languages, is set
  aside.
- **Models.** The model's feature width depends on the symptom list, not the
  surface forms, so the committed models still load. Production `/ready` is
  green.
- **Covered by.** New rows in `RED_FLAG_MATRIX` and
  `test_a_blocked_nose_is_not_breathlessness` in `test_triage.py`.

### 3.9 `1d4fb6a` — Escalate emergencies described as events

**Problem.** These notes came back as TELECONSULT, GP visit or SPECIALIST:

- "my son drank pesticide"
- "আমি আত্মহত্যা করতে চাই" (I want to commit suicide)
- a child pulled out of a pond
- lips and throat swelling after a bee sting
- a baby who will not drink
- headache with blurred vision at 8 months pregnant

These are events, not symptoms, so the lexicon had nothing to match.

**Change.** A new module, `backend/app/ai/emergency_events.py`. It reads the
note and any free-text answer in Bangla, Banglish and English, and returns
flags in the same `{flag, en, bn}` shape as the red-flag rules.

| Flag | Fires on |
|---|---|
| `possible_poisoning` | poison, pesticide, insecticide, rat poison, kerosene or bleach swallowed, overdose, too many pills; কীটনাশক, বিষ খেয়েছে, ঘুমের ওষুধ বেশি; `bish kheyeche`, `kitnashok`. Not "food poisoning". |
| `self_harm_risk` | kill myself, suicide, want to die, don't want to live, cutting myself; আত্মহত্যা, মরে যেতে চাই, বাঁচতে চাই না; `attohotta`, `more jete chai` |
| `drowning_incident` | drown, near-drowning, pulled out of / fell into water or a pond; পুকুরে ডুবে, পানিতে পড়ে; `panite dube` |
| `possible_anaphylaxis` | throat closing, tongue swelling, anaphylaxis; or an allergen (sting, allergy) plus swelling of the lips, mouth, tongue or throat (NHS wording) |
| `child_danger_sign` | WHO IMCI general danger signs in a child under 5 (age given, or baby/শিশু/বাচ্চা): not able to drink or breastfeed, vomits everything |
| `pregnancy_danger_sign` | pregnant + headache + blurred vision (WHO danger sign, possible pre-eclampsia) |

**How it plugs in.** It is called from `interview_safety_flags()` in
`follow_up.py`. Every path goes through that function: the triage engine,
saved assessments (`/triage/sessions`), the SMS and IVR channel, and the
adaptive interview (`/triage/follow-up`). Like the red-flag rules, it can only
escalate.

**Important design rule.** The module is deliberately **not** part of
`RED_FLAG_RULES`. `features.py` builds one model feature per entry in that
table. Adding an entry changes the feature width, and every committed model
would refuse to score (`ModelArtifactError`, a 503 in production). The test
`test_events_do_not_change_the_model_features` pins this. To support a new
event or phrase, edit `emergency_events.py`, not `safety.py`.

**Negation.** An event is ignored only when the negation sits right next to it:

- one of the 3 English tokens before it ("no suicidal thoughts",
  "I don't want to die")
- the Bangla or Banglish token right after it ("মরে যেতে চাই না")

Further-away negations are ignored on purpose, because missing a real event
costs more than an extra referral.

**Covered by.** `backend/tests/test_emergency_events.py`:

- 27 event phrasings, checked on all three paths
- 11 lookalikes that must not fire, including "food poisoning", বিষণ্ণতা
  (depression), বিষয় (subject), "swollen tonsils", "drowsy", and "I don't
  want to die, I just have a cough"

The README "Clinical safety" row and the pipeline diagram mention the new layer.

### 3.10 `d92500a` — Label fictional doctor profiles

- **Problem.** The demo doctor and the 50 seeded doctors are fictional, but
  `doctors.html` and `doctor-profile.html` showed them with registration-style
  numbers and a "✔ BMDC verified" badge, and they could be booked.
- **Change.**
  - New module `backend/app/modules/doctors/demo_profiles.py`.
    `is_demo_profile(email)` is true for any address on `sasthosetu.gov.bd`
    or its subdomains. That covers the demo doctor and every
    `*@doctors.sasthosetu.gov.bd` seeded doctor.
  - `/doctors/id/{doctor_id}` and `/doctors/match` now return `demo_profile`.
  - The two pages show "Demo profile — not a real doctor" (ডেমো প্রোফাইল —
    আসল চিকিৎসক নন) instead of the verified badge.
- **Recommendations.** Your commit `a30ded5` already excludes these profiles
  from `/recommendations/doctors` and the nearby-doctor card. A test now pins
  that exclusion.
- **No schema or data change.**
- **Covered by.** `backend/tests/test_demo_profiles.py`.

### 3.11 `0e7128e` — Stop creating published demo logins on public deployments

**Problem.** `scripts/seed_database.py` runs on every Render start
(`SEED_ON_START=true`). It:

- created `admin@sasthosetu.gov.bd` / `Admin@12345`, the demo patient and the
  demo doctor, with no production check
- gave the 50 seeded doctor accounts the password `Doctor@12345`
- re-enabled and re-promoted the demo accounts on every restart

With the README's admin password, anyone could list every user's name, email
and phone, delete accounts, and mark any self-registered doctor as BMDC
verified.

**Change.**

- **Demo accounts.** Created by default only when `APP_ENV` is `development`
  or `test`. Staging and production need `SEED_DEMO_ACCOUNTS=true`.
  `docker-compose.yml` sets it, so the local Docker stack still has the
  README logins.
- **Seeded doctors.** Still created everywhere, because booking needs them.
  Outside demo environments each gets a random password that nobody holds.
- **Existing accounts.** The seed no longer changes them, so an admin's
  disable or role change sticks.
- **Warnings.** On staging and production, the seed log prints, for example:
  `WARNING: the password published in scripts/seed_database.py still works for admin@sasthosetu.gov.bd. Change it or disable the account.`
- **Docs.** `.env.example`, `docs/DEPLOYMENT.md` and the README "Demo
  accounts" section explain the setting.

**Nothing in the live database was changed or deleted**, so nobody was locked
out. The live demo accounts still have their published passwords (section 4).

**Covered by.** `backend/tests/test_demo_accounts.py`.

### 3.12 `859141a` — Deploy to Render only after CI passes

- **Change.** `autoDeployTrigger: commit` is now
  `autoDeployTrigger: checksPass`. Render waits for the commit's GitHub checks
  before deploying.
- **Note.** The setting comes from `render.yaml`, so it applies only if the
  Render service syncs its blueprint. Please confirm in the dashboard
  (section 4).

### 3.13 `03b61da` — Give the interview evaluation step the settings it needs

- **Problem.** Once the test suite passed, the next step,
  `ml/evaluate_interview.py`, crashed with `ValueError: DATABASE_URL is
  required`.
- **Cause.** The step was added in `32c3af3`, while the job was already
  failing, so it had never run. The script imports the app, and
  `app/core/config.py` needs `DATABASE_URL` when it is imported.
- **Change.** The step now sets `APP_ENV`, `DATABASE_URL` (in-memory SQLite)
  and `SECRET_KEY`, the same as the other steps that import the app.

---

## 4. Still open: needs your decision or your access

In order of importance:

1. **Change the published passwords on the live site.**
   - Affected accounts: `admin@sasthosetu.gov.bd`, `patient@sasthosetu.gov.bd`
     and `doctor@sasthosetu.gov.bd`, plus the 50 `*@doctors.sasthosetu.gov.bd`
     accounts.
   - They still accept the passwords in the README and the seed script.
   - The admin password matters most. It gives anyone the admin powers listed
     in 3.11.
   - The demo accounts can be changed on the Account page. The 50 seeded
     doctors are easier to change with a small one-off script, which we can
     write if you want.
   - After that, remove the Administrator row from the "Live demo" table at
     the top of `README.md`.
   - Note: this would also change the logins judges use, if the AIBC
     submission pack lists them.
2. **Check the Render auto-deploy setting.** In the dashboard, the service's
   Auto-Deploy setting should now read "After CI checks pass" (not "On
   commit"). If it does not, the blueprint is not syncing, and you should
   change it by hand.
3. **Protect `main`.** This needs the repository admin, which is you.
   - Require the CI checks and one review before merging.
   - Three accounts can push to `main`, and the models are pickle (`.joblib`)
     files, which run code when loaded. A bad push could run code in
     production.
4. **The rate limiter may throttle the whole live site. Likely, but not
   confirmed.**
   - `RateLimitMiddleware` allows 120 requests per minute per client, and every
     page asset counts. One `triage.html` load makes 16 requests, so about 7
     page loads a minute hit the limit. We saw `429 Too Many Requests` on a
     local server while testing.
   - `_client_key()` uses the connecting address, and reads `X-Forwarded-For`
     only when `TRUSTED_PROXY_CIDRS` is set. `render.yaml` does not set it.
     On Render every request comes through Render's proxy, so all visitors may
     share one bucket.
   - We did not test this against production.
   - Suggested fixes: exempt static files (`.html`, `.js`, `.css`, images)
     from the limiter, and set `TRUSTED_PROXY_CIDRS` for Render's proxy so
     each visitor gets their own bucket.
5. **The `sasthosetu.gov.bd` email domain.**
   - The project uses addresses on a Bangladesh government domain it does not
     own.
   - Changing it needs a data migration, and it changes the demo logins.
6. **The scraped doctor directory.**
   - `data/seed/regional_doctor_directories.json` lists 1,820 real doctors
     from Healthindex.bd and others.
   - Please check those sites' terms, and how often the list should be
     refreshed. Doctors move.
7. **Imaging screens with low specificity.**
   - Verified viral rash: 18.9%. Smartphone lesion: 35.0%.
   - Most positives are false referrals, which land on the doctors this
     project is trying to save time for.
8. **The next model retrain will move the metrics.**
   - The training corpus is generated from the lexicon, so the new phrases
     add harder notes to the held-out set.
   - On our machine, rebuilding before and after the change moved macro-F1
     from 0.9448 to 0.9375 and under-triage from 112 to 135. Level-5
     (emergency) recall did not change.
   - These numbers are for the classifier alone. The deterministic rules
     catch those notes at run time.
   - We did not commit retrained models. Production still serves your
     committed models, and `triage_metrics.json` still describes them.

---

## 5. Behaviour you will notice

- New emergency reasons appear on result cards. Examples: "Swallowed poison,
  pesticide or too much medicine — poisoning emergency" and "Thoughts of
  suicide or self-harm — urgent support needed now".
- On the image page, typed symptoms without a category go through. A photo
  without a category asks for the category.
- The doctors list and profile pages show "Demo profile — not a real doctor"
  for seeded doctors.
- Re-running the seed no longer restores a demo account you changed. In
  development, delete the SQLite file and seed again for a fresh set.
- A fresh production database has no demo logins unless
  `SEED_DEMO_ACCOUNTS=true`.
- Render waits for CI before deploying.
- Voice input works on API-served pages (Render, and `localhost:8000`).

## 6. Files added

| File | Purpose |
|---|---|
| `backend/app/ai/emergency_events.py` | Emergency events read from the note |
| `backend/app/modules/doctors/demo_profiles.py` | Identifies fictional doctor profiles |
| `backend/tests/test_emergency_events.py` | Event layer tests |
| `backend/tests/test_demo_accounts.py` | Seed and demo-login tests |
| `backend/tests/test_demo_profiles.py` | Demo profile label tests |
| `docs/REVIEW_FIXES_2026-12-14.md` | This report |
| `docs/TESTING_REVIEW_FIXES_2026-12-14.md` | How to test the changes |
| `docs/TESTING_REVIEW_FIXES_2026-12-14_BN.md` | The same guide in Bangla |
