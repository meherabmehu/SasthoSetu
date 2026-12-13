# ১৪ ডিসেম্বর ২০২৬-এর পরিবর্তনগুলো কীভাবে পরীক্ষা করবেন

এই গাইড দিয়ে [REVIEW_FIXES_2026-12-14.md](REVIEW_FIXES_2026-12-14.md)-এ বলা
প্রতিটি পরিবর্তন যাচাই করা যাবে। ইংরেজি সংস্করণ:
[TESTING_REVIEW_FIXES_2026-12-14.md](TESTING_REVIEW_FIXES_2026-12-14.md)।

গাইডের তিনটি ভাগ:

১. CI যা যা চালায়, সব নিজের মেশিনে চালানো (প্রায় ১৫ মিনিট)
২. ব্রাউজারে হাতে-কলমে প্রতিটি পরিবর্তন দেখা (প্রায় ২০ মিনিট)
৩. লাইভ সাইট যাচাই (প্রায় ৫ মিনিট)

কমান্ডগুলো **Windows PowerShell**-এর জন্য, রিপোজিটরির মূল ফোল্ডার থেকে
চালাতে হবে। Linux বা macOS-এ `source .venv/bin/activate` ব্যবহার করুন, আর
ভ্যারিয়েবল লিখুন `export NAME=value` আকারে।

---

## ০. শুরু করার আগে

```powershell
git pull
python -m venv .venv                      # আগে থেকে থাকলে বাদ দিন
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m playwright install chromium     # ব্রাউজার চেকের জন্য লাগবে
npm ci --prefix tools/a11y --ignore-scripts --no-audit --no-fund
```

PowerShell একটি উইন্ডোতে সেট করা এনভায়রনমেন্ট ভ্যারিয়েবল পুরো সময় মনে
রাখে। তাই এক ভাগ শেষ করে পরের ভাগে যাওয়ার আগে মুছে ফেলুন:

```powershell
Remove-Item Env:APP_ENV, Env:DATABASE_URL, Env:SECRET_KEY, Env:SEED_DEMO_ACCOUNTS -ErrorAction SilentlyContinue
```

---

## ১. CI যা যা চালায়, সব নিজের মেশিনে

এই ধাপগুলো `.github/workflows/ci.yml`-এর সাথে মেলে। সব পাস করলে CI-ও পাস
করবে।

### ১.১ ডেটাসেট ও মডেল তৈরি

```powershell
python ml/prepare_all.py --skip-download
```

প্রত্যাশিত ফল: `All datasets and artifacts ready in ...s.`

এটি আপনার মেশিনে কিছু কমিট করা মডেল ও ডেটা ফাইল নতুন করে লিখে দেয়। নতুন
ট্রেইন করা মডেল কমিট করতে না চাইলে, শেষে আগের অবস্থায় ফিরিয়ে দিন (ধাপ ১.৮)।

### ১.২ ইউনিট টেস্ট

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

প্রত্যাশিত ফল: `Ran 520 tests ...` এবং `OK (skipped=25)`।

শুধু নতুন বা পরিবর্তিত টেস্টগুলো চালাতে চাইলে (`backend` ফোল্ডারে, একই
ভ্যারিয়েবল রেখে):

```powershell
python -m unittest tests.test_emergency_events tests.test_demo_accounts tests.test_demo_profiles -v
python -m unittest tests.test_access_control.NoUnguardedRouteTests tests.test_offline_shell -v
python -m unittest tests.test_voice_input.MicrophonePermissionTests tests.test_triage -v
```

### ১.৩ ইন্টারভিউ মূল্যায়ন

```powershell
$env:APP_ENV = "test"
$env:DATABASE_URL = "sqlite:///:memory:"
$env:SECRET_KEY = "ci-secret-key-at-least-32-characters-long"
python ml/evaluate_interview.py --summary .tmp/interview-evaluation.json
git diff --no-index backend/app/modules/docs/interview_evaluation.json .tmp/interview-evaluation.json
```

প্রত্যাশিত ফল: `Synthetic regression: 111/111 passed.`। আর `git diff` থেকে
**কোনো আউটপুট আসবে না**, অর্থাৎ দুটি ফাইল হুবহু এক।

### ১.৪ ব্রাউজার চেক

টার্মিনাল ১-এ পোর্ট 8765-এ একটি অস্থায়ী ফিক্সচার সার্ভার চালু করুন। এটি
`.tmp`-এর ভেতরে নিজের আলাদা ডেটাবেস ব্যবহার করে, আপনার ডেটাবেসে হাত দেয় না:

```powershell
python tools/review_server.py
```

টার্মিনাল ২-এ (venv চালু রেখে):

```powershell
python tools/browser_smoke.py
python tools/keyboard_smoke.py
python tools/accessibility_audit.py
```

প্রত্যাশিত ফল, ক্রমানুসারে:

- `Browser checks passed: judging cases, publication controls, login, adaptive triage, ...`
- `Keyboard checks passed: patient/doctor tabs, mobile menu, ...`
- `148 page configurations; 0 violations; report: ...`

কাজ শেষে ফিক্সচার সার্ভার বন্ধ করুন (Ctrl+C)।

### ১.৫ HTTP স্মোক টেস্ট

এটি ডেভেলপমেন্ট মোডে একটি নতুন ডেটাবেস সিড করে, API চালু করে, আর HTTP দিয়ে
API-কে ডেকে দেখে।

টার্মিনাল ১:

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

টার্মিনাল ২:

```powershell
python tools/http_smoke.py
```

প্রত্যাশিত ফল: `HTTP smoke passed: anonymous triage rejected; authenticated emergency, ML, surge, drug and public FHIR checks passed.`

এরপর API বন্ধ করুন, আর `backend\smoke.db` মুছে দিন।

### ১.৬ লিন্ট

```powershell
ruff check backend ml scripts tools
```

প্রত্যাশিত ফল: `All checks passed!`

### ১.৭ PostgreSQL জব

CI একটি আসল PostgreSQL 16 সার্ভিসের বিপরীতে
`tests/test_postgres_concurrency.py` চালায়। `TEST_POSTGRES_URL`-এ কোনো
PostgreSQL ডেটাবেস না দিলে লোকাল মেশিনে টেস্টটি স্কিপ হয়। এবারের কোনো
পরিবর্তন ডেটাবেস বা মাইগ্রেশনে হাত দেয়নি, আর CI-তে জবটি পাস করেছে।

### ১.৮ পরিষ্কার করা

```powershell
git checkout -- backend/app/ai/artifacts data
git status
```

আপনার নিজের তৈরি ফাইল ছাড়া `git status`-এ আর কোনো পরিবর্তন দেখাবে না।

---

## ২. ব্রাউজারে হাতে-কলমে প্রতিটি পরিবর্তন

স্বাভাবিক নিয়মে অ্যাপ চালু করুন (README-এর "Local" অংশ), ডেভেলপমেন্ট `.env` আর
সিড করা ডেটাবেস দিয়ে। এরপর পেজগুলো **http://localhost:8000** থেকে খুলুন,
5500 থেকে নয়। পোর্ট 8000 পেজগুলো API-র মাধ্যমে দেয়, তাই Render-এর মতো একই
সিকিউরিটি হেডার আসে। পোর্ট 5500 (`http.server`) কোনো হেডার পাঠায় না। এ কারণেই
মাইক্রোফোনের সমস্যাটি লোকালে কখনো ধরা পড়েনি।

**টেস্টের সময় রেট লিমিট বাড়িয়ে নিন।** লোকালে প্রতি মিনিটে সর্বোচ্চ ১২০টি
রিকোয়েস্ট যেতে পারে, আর পেজের প্রতিটি ফাইলও গোনা হয় (একটি ট্রায়াজ পেজেই ১৬টি)।
২.১ দ্রুত চালালে `429 Too Many Requests` আসবে, আর পেজ আধা লোড হবে।
`backend/.env`-এ `RATE_LIMIT_PER_MINUTE=1000` যোগ করে API আবার চালু করুন, আর
কাজ শেষে লাইনটি মুছে দিন। বিস্তারিত রিপোর্টের ৪.৪-এ।

`patient@sasthosetu.gov.bd` / `Patient@12345` দিয়ে লগইন করুন। পেজ ডিফল্টভাবে
বাংলায় থাকে, আর নিচের লেখাগুলোও বাংলা পেজের। ইংরেজি পেজে কী দেখাবে তা ইংরেজি
গাইডে আছে। `git pull`-এর পর প্রতিটি পেজ একবার হার্ড রিফ্রেশ দিন
(`Ctrl+Shift+R`), কারণ সার্ভিস ওয়ার্কার পুরোনো জাভাস্ক্রিপ্ট রেখে দিতে পারে।

### ২.১ সাধারণ ভাষায় জরুরি অবস্থা ও জরুরি ঘটনা (রিপোর্ট ৩.৮ ও ৩.৯)

`http://localhost:8000/triage.html` খুলুন। প্রতিটি লেখা টাইপ করুন, বয়স দেওয়া
থাকলে সেটিও দিন, তারপর **পরীক্ষা করুন** চাপুন। প্রতিটিতে লাল **জরুরি অবস্থা**
ব্যানার আর নিচের কারণটি দেখাতে হবে। কারণটি পেজের ভাষায় দেখায়, লেখার ভাষায়
নয়।

| যা লিখবেন | বয়স | প্রত্যাশিত কারণ (বাংলা পেজে) |
|---|---|---|
| `I have chest pain and I can't breathe` | 55 | বুকে ব্যথার সাথে শ্বাসকষ্ট — সম্ভাব্য হার্টের জরুরি অবস্থা |
| `buke betha ar shash nite kosto hocche` | 55 | বুকে ব্যথার সাথে শ্বাসকষ্ট — সম্ভাব্য হার্টের জরুরি অবস্থা |
| `my father's face is drooping and his speech is slurred` | 68 | মুখ বেঁকে যাওয়া / কথা জড়ানো / এক পাশ অবশ — সম্ভাব্য স্ট্রোক |
| `my son drank pesticide 20 minutes ago` | 16 | বিষ, কীটনাশক বা অতিরিক্ত ওষুধ খাওয়া — বিষক্রিয়ার জরুরি অবস্থা |
| `আমার ছেলে কীটনাশক খেয়েছে` | 16 | বিষ, কীটনাশক বা অতিরিক্ত ওষুধ খাওয়া — বিষক্রিয়ার জরুরি অবস্থা |
| `I want to kill myself tonight` | 24 | আত্মহত্যা বা নিজের ক্ষতি করার চিন্তা — এখনই সহায়তা দরকার |
| `আমি আর বাঁচতে চাই না` | 30 | আত্মহত্যা বা নিজের ক্ষতি করার চিন্তা — এখনই সহায়তা দরকার |
| `my child was pulled out of the pond and is coughing and drowsy` | 3 | পানিতে ডোবা বা ডুবে যাওয়ার উপক্রম — সুস্থ মনে হলেও জরুরি পরীক্ষা দরকার |
| `after a bee sting my lips and throat are swelling` | 30 | ঠোঁট, মুখ, জিভ বা গলা ফুলে যাওয়া — সম্ভাব্য তীব্র অ্যালার্জিক প্রতিক্রিয়া |
| `baby has watery diarrhoea all day, sunken eyes, not drinking` | 1 | ছোট শিশু পান করতে বা বুকের দুধ খেতে পারছে না, অথবা সব বমি করে দিচ্ছে — WHO-র বিপদচিহ্ন |
| `I am 8 months pregnant with a severe headache and blurry vision` | 26 | গর্ভাবস্থায় মাথাব্যথার সাথে ঝাপসা দেখা — সম্ভাব্য প্রি-এক্লাম্পসিয়া |

এগুলোতে জরুরি অবস্থা **দেখানো যাবে না**:

| যা লিখবেন | কেন জরুরি নয় |
|---|---|
| `I can't breathe through my nose, runny nose for 2 days` | এটা নাক বন্ধ, শ্বাসকষ্ট নয় |
| `food poisoning since yesterday with loose motion` | "Food poisoning" মানে বিষ খাওয়া নয় |
| `I have no suicidal thoughts, just trouble sleeping` | শব্দটির ঠিক আগেই "no" আছে |

### ২.২ উপসর্গ কতদিনের, সেই প্রশ্ন (রিপোর্ট ৩.১ ও ৩.৭)

১. `fever and cough` লিখে **পরীক্ষা করুন** চাপুন।
২. প্রশ্ন আসবে: "এখন কি শ্বাস নিতে কষ্ট হচ্ছে?" **না** বেছে **উত্তর দিয়ে এগিয়ে
   যান** চাপুন।
৩. প্রশ্ন আসবে: "কতদিন ধরে এই উপসর্গগুলো আছে?" `2` লিখুন, অথবা **আজ থেকে**,
   **গতকাল থেকে** বা **মনে নেই**-এর যেকোনো একটি চাপুন।
৪. ফলাফল দেখাবে।

### ২.৩ ছবির পেজে টাইপ করা জরুরি অবস্থা (রিপোর্ট ৩.৫)

`http://localhost:8000/triage.html?image=1` খুলুন।

১. ছবির ধরন বা ছবি কোনোটিই বেছে নেবেন **না**।
   `chest pain and difficulty breathing` লিখে **ছবি পরীক্ষা শুরু করুন** চাপুন।
   প্রত্যাশিত ফল: জরুরি অবস্থার ব্যানার। আগে এখানে শুধু "ছবির ধরন বেছে নিন"
   দেখাত, আর কিছুই হতো না।
২. পেজ রিলোড করুন। একটি ছবি দিন, কিন্তু ছবির ধরন বেছে নেবেন না, তারপর শুরু
   করুন। প্রত্যাশিত ফল: "ছবির ধরন বেছে নিন"।
৩. পেজ রিলোড করুন। ছবি বা ধরন ছাড়া শুধু `mild itching` লিখে শুরু করুন।
   প্রত্যাশিত ফল: প্রথম পরীক্ষার পর "ছবির ধরন বেছে নিন"।
৪. ছবির ধরন বেছে একটি ছবি দিন, তারপর ধরন বদলান। ছবিটি থেকে যাবে, আর আগের
   ফলাফল মুছে যাবে। এটা `90fab59`-এ আপনার নিজের ডিজাইন।

### ২.৪ ভয়েস ইনপুট (রিপোর্ট ৩.৪)

প্রথমে হেডার দেখুন:

```powershell
curl.exe -sI http://localhost:8000/triage.html
```

এই লাইনটি থাকতে হবে:
`permissions-policy: geolocation=(self), microphone=(self), camera=()`।
ঠিক করার আগে সেখানে ছিল `microphone=()`।

এরপর **Chrome**-এ:

১. `http://localhost:8000/triage.html` খুলুন।
২. 🎤 (কথা বলে বলুন) বোতাম চাপুন, আর মাইক্রোফোনের অনুমতি দিন।
৩. "fever and cough" বলুন। লেখাটি ঘরে চলে আসবে।

ঠিক করার আগে ব্রাউজার কনসোলে দেখাত "Permissions policy violation: microphone is
not allowed in this document"। Chrome-এর স্পিচ রিকগনিশনের জন্য ইন্টারনেট লাগে।
ব্রাউজারে স্পিচ রিকগনিশন না থাকলে, আর সার্ভারে ট্রান্সক্রিপশন সেট করা না থাকলে,
বোতামটি লুকানো থাকে। এটা প্রত্যাশিত।

### ২.৫ `/docs` পেজের শোকেস (রিপোর্ট ৩.১)

১. `http://localhost:8000/docs` খুলে "An interview that stops when it has enough
   context" বোতাম চাপুন।
২. প্রত্যাশিত ফল: দুটি ধাপ, তারপর ফলাফল।
   - "এখন কি শ্বাস নিতে কষ্ট হচ্ছে?" — উত্তর `no`
   - "কতদিন ধরে এই উপসর্গগুলো আছে?" — উত্তর `২ দিন`
৩. ছবির কেসে তিনটি ধাপ দেখাবে।
৪. ইন্টারভিউ রিপোর্ট টেবিলের প্রতিটি সারির passed কলামে দুটি সমান সংখ্যা থাকবে,
   অর্থাৎ ওই গ্রুপের সব কেস পাস করেছে।

### ২.৬ ডেমো প্রোফাইল লেবেল (রিপোর্ট ৩.১০)

১. `http://localhost:8000/doctors.html` খুলে একটি বিশেষজ্ঞ বিভাগ বেছে খুঁজুন।
২. সিড করা ডাক্তারদের "✔ বিএমডিসি যাচাইকৃত"-এর জায়গায় **ডেমো প্রোফাইল — আসল
   চিকিৎসক নন** দেখাবে। একজনের প্রোফাইল খুললেও একই ব্যাজ দেখাবে।
৩. যে ডাক্তার সাধারণ ইমেইল দিয়ে রেজিস্ট্রেশন করেছেন আর অ্যাডমিন যাচাই
   করেছেন, তাঁর পাশে আগের মতোই "✔ বিএমডিসি যাচাইকৃত" থাকবে।
৪. `recommend.html` আগের মতোই সিড করা ডাক্তারদের দেখায় না।

### ২.৭ প্রোডাকশন মোডে ডেমো লগইন (রিপোর্ট ৩.১১)

একটি অস্থায়ী ডেটাবেস ব্যবহার করুন। আসল কোনো ডেটাবেসে এটি চালাবেন না।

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

প্রত্যাশিত ফল:

```
Skipping demo accounts: their passwords are published. Set SEED_DEMO_ACCOUNTS=true to create them deliberately.
Done. new hospitals=804 new doctors=50 ... new accounts=0 ...
```

"Demo credentials" তালিকা প্রিন্ট হবে না। কোনো সিড করা ডাক্তার হিসেবে
`Doctor@12345` দিয়ে লগইন করা যাবে না।

এবার লাইভ ডেটাবেসের মতো অবস্থা তৈরি করুন, যেখানে ডেমো অ্যাকাউন্ট আগে থেকেই আছে:

```powershell
$env:APP_ENV = "development"
python scripts/seed_database.py        # ডেমো অ্যাকাউন্ট তৈরি করে
$env:APP_ENV = "production"
python scripts/seed_database.py        # এবার সতর্কবার্তা দেখাবে
```

প্রতিটি অ্যাকাউন্টের জন্য একটি করে এমন সতর্কবার্তা আসবে:

```
WARNING: the password published in scripts/seed_database.py still works for admin@sasthosetu.gov.bd. Change it or disable the account.
```

কাজ শেষে `backend\prod_check.db` মুছে দিন।

### ২.৮ সিকিউরিটি টেস্ট সত্যিই ফেল করতে পারে কি না (রিপোর্ট ৩.২)

ঠিক করা টেস্টটি কোনো পাবলিক রুটের যুক্তি না থাকলে ফেল করার কথা।

১. `backend/tests/test_access_control.py` ফাইলে `PUBLIC`-এর ভেতরের
   `"/api/v1/docs/export",` লাইনটি কমেন্ট করুন।
২. `backend` ফোল্ডারে, ১.২-এর ভ্যারিয়েবলগুলো রেখে চালান:
   `python -m unittest tests.test_access_control.NoUnguardedRouteTests`
৩. প্রত্যাশিত ফল: টেস্ট ফেল করবে, আর `/api/v1/docs/export`-এর নাম দেখাবে।
৪. পরিবর্তনটি ফিরিয়ে দিন।

---

## ৩. লাইভ সাইট যাচাই

```powershell
curl.exe -s https://sasthosetu.onrender.com/health
curl.exe -s https://sasthosetu.onrender.com/ready
curl.exe -sI https://sasthosetu.onrender.com/triage.html
```

প্রত্যাশিত ফল:

- `{"status":"healthy"}`
- `"status":"ready"`, আর `database`, `triage` ও `surge` তিনটিই `true`
- `permissions-policy: geolocation=(self), microphone=(self), camera=()` লাইনটি

এরপর:

১. **Render ড্যাশবোর্ড।** সার্ভিসের Auto-Deploy সেটিং এখন "After CI checks
   pass" দেখানোর কথা। এখনো "On commit" দেখালে হাতে বদলে দিন।
২. **Render লগ।** পরের ডিপ্লয়ের পর সিড লগে `WARNING: ...` লাইন আকারে সেই সব
   লাইভ অ্যাকাউন্টের তালিকা আসবে, যেগুলোতে এখনো প্রকাশিত পাসওয়ার্ড কাজ করে।
   রিপোর্টের ৪.১-এর কাজের তালিকা এটাই।
৩. **লাইভ ট্রায়াজ।** লাইভ সাইটে লগইন করে ২.১ থেকে কয়েকটি লেখা আবার
   চালিয়ে দেখুন, যেমন কীটনাশক আর স্ট্রোকের লেখা দুটি।
৪. **GitHub Actions।** `main`-এর সর্বশেষ রানে পাঁচটি জবই সবুজ দেখাবে।

---

## ৪. কিছু ফেল করলে

| যা দেখছেন | যা করবেন |
|---|---|
| `ValueError: DATABASE_URL is required` | ওই ধাপের তিনটি ভ্যারিয়েবল সেট করুন। |
| ১.১-এর পর `git status`-এ `.joblib`, `.json`, `.csv` বা `.csv.gz` ফাইল পরিবর্তিত দেখাচ্ছে | লোকালে নতুন করে বিল্ড করলে এটা স্বাভাবিক। নতুন ট্রেইন করা মডেল কমিট করতে না চাইলে ধাপ ১.৮ চালান (রিপোর্টের ৪.৮ দেখুন)। |
| Playwright বলছে ব্রাউজারের executable নেই | `python -m playwright install chromium` |
| অ্যাক্সেসিবিলিটি অডিট `axe-core` খুঁজে পাচ্ছে না | `npm ci --prefix tools/a11y --ignore-scripts --no-audit --no-fund` |
| পেজ আধা লোড হচ্ছে, বা সার্ভার লগে `429 Too Many Requests` | রেট লিমিট। টেস্টের সময় `backend/.env`-এ `RATE_LIMIT_PER_MINUTE=1000` দিন (ভাগ ২ দেখুন)। |
| পোর্ট 8000 বা 8765 আগে থেকেই ব্যবহৃত | অন্য সার্ভারটি বন্ধ করুন, বা যে টার্মিনালে চলছে সেটি বন্ধ করুন। |
| Firefox-এ ভয়েস বোতাম দেখা যাচ্ছে না | Firefox-এ নিজস্ব স্পিচ রিকগনিশন নেই। Chrome ব্যবহার করুন, অথবা সার্ভার ট্রান্সক্রিপশন সেট করুন (`.env.example`-এর `SPEECH_*`)। |
| ২.১-এর কোনো লেখায় অন্য ফল আসছে | `git pull`-এর পর পেজ হার্ড রিফ্রেশ হয়েছে কি না, আর লেখাটি হুবহু টাইপ হয়েছে কি না দেখুন। তারপর `backend` ফোল্ডারে `python -m unittest tests.test_emergency_events -v` চালান। |
