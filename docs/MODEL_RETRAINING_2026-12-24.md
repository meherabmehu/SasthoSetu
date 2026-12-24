# Model retraining — 2026-12-24

What changed in the models since the [2026-11-04 imaging release](MODEL_RETRAINING_2026-11-04.md),
why, and what it measured. Everything here is demo/research only and is not a
clinical validation.

## Image screens: pretrained image features

**Why.** Every image screen used the same 32 handcrafted measurements. They
are explainable, but they cannot see texture and structure, and it showed: the
verified viral-rash screen left only 19% of healthy photographs alone, and the
smartphone-lesion screen sent three in four people to a doctor.

**What.** Each image now also passes through DINOv2-small (Meta, Apache-2.0),
a frozen pretrained vision model run through ONNX Runtime on the CPU. Its 768
features follow the 32 handcrafted ones, and each screen's classifier is
retrained on all 800 (`app/ai/image_embedding.py`, `ml/imaging_training.py`).
DINOv2 itself is not trained. The 24 MB quantised model file is committed with
its source, licence and SHA-256, and the hash is checked before loading.

**How it was judged.** Same frozen split as November (the split files are
byte-identical), same classifier search, same rule for the threshold (the
highest that catches 90% of positives in the validation photographs), same
release gate. One rule was added after seeing the results: a candidate is
not served if it misses more than 1% more of the positive test cases than the
model it would replace.

| Screen | Missed positives | Referred | Specificity | Macro-F1 | AUC | Served |
|---|---|---|---|---|---|---|
| Pigmented lesion (HAM10000) | 22 → 20 of 193 | 47.2% → 48.2% | 63.1% → 62.0% | 0.433 → 0.648 | 0.859 → 0.879 | new |
| Tuberculosis | 63 → 67 of 590 | 36.9% → 35.6% | 81.7% → 83.1% | 0.855 → 0.920 | 0.949 → 0.966 | new |
| Viral rash (MSID) | 9 → 8 of 55 | 51.0% → 32.7% | 67.3% → 96.9% | 0.515 → 0.855 | 0.817 → 0.986 | new |
| Verified viral rash (MSLD) | 2 → 1 of 58 | 86.6% → 67.7% | 18.9% → 49.1% | 0.385 → 0.699 | 0.667 → 0.866 | new |
| Diabetic retinopathy | 4 → 5 of 58 | 53.6% → 37.7% | 53.3% → 71.7% | 0.432 → 0.592 | 0.789 → 0.896 | new |
| Smartphone lesion (PAD) | 18 → 24 of 141 | 74.8% → 50.9% | 35.0% → 74.6% | 0.341 → 0.575 | 0.719 → 0.862 | old |
| Oral cancer | 67 → 78 of 693 | 47.4% → 44.8% | 93.1% → 96.6% | 0.919 → 0.935 | 0.980 → 0.984 | old |

| Pneumonia (published split) | 30 → 2 of 390 | — | about 54% → 80% | 0.745 → 0.911 | 0.872 → 0.983 | new |
| General skin, DermNet (published split) | 18 → 27 of 583 urgent told to watch it | — | — | 0.381 → 0.584 | — | old |

Every screen separates its classes better. Six were replaced. The
smartphone-lesion model is much better at any fixed catch rate (at the old
model's 123 of 141 it would wrongly refer 31% of benign lesions instead of
63%), but at its own validation-chosen threshold it misses six more cancers,
so it is held back until a clinician decides the operating point. The oral
model's small specificity gain does not justify 11 more missed carcinomas, and
DermNet's better diagnosis does not justify nine more urgent cases told to
watch it.

**Serving.** ONNX Runtime and its three small dependencies are pinned in
`backend/requirements.txt`, which the Render image installs. The step adds
about 70 MB of memory and a fraction of a second per photograph on one CPU
thread. The Vercel bundle has no room for it, so it leaves ONNX Runtime and
the model file out, and there the six replaced screens report themselves
unavailable instead of failing. `promote_imaging.py` now checks a candidate's
feature count against its recorded feature set, and keeps the release record
of screens it was not asked to promote.

**Reproduce.**

```powershell
$env:SASTHOSETU_ARTIFACT_DIR = '.tmp/imaging-candidates'
# Run ml/train_{skin,tb,pad,mpox,msld,dr,oral}_model.py individually.
python ml/evaluate_imaging.py skin tb pad mpox msld dr oral --artifacts .tmp/imaging-candidates
python ml/promote_imaging.py --source .tmp/imaging-candidates --datasets skin tb mpox msld dr
# The pneumonia and DermNet scripts write their metrics directly; compare
# .tmp/imaging-candidates/{chest_xray,dermnet}_metrics.json by hand.
python ml/train_chest_xray_model.py
python ml/train_dermnet_model.py
```

The embeddings are cached in `data/real/_cache/features/` against the image
files and the model hash. Computing them for the seven collections (about
43,000 images) took about 1 hour 45 minutes on an 8-core laptop CPU, shared
with other work.

## Triage: lean to the more urgent level when unsure

Taking the most likely level rated 97 of 2,523 held-out cases less urgent than
their label, 65 of them urgent or emergency cases rated lower. A higher level
is now chosen whenever the probability of that level or above reaches a
threshold tuned on validation (0.30 emergency, 0.20 urgent, 0.20 see a
doctor). Under-triage falls to 36 (28 urgent or emergency), over-triage rises
from 64 to 160, and macro-F1 moves from 0.9469 to 0.9377. Emergency recall
stays 1.0 and no case is off by three or more levels. Retraining from
feedback now also refuses a candidate that raises under-triage. See the
[triage card](model_cards/triage.md).

## Likely-cause ranker: burns

The grouped split had put every burn combination into the test partition, so
the ranker had never seen a burn and called one an envenomation. A condition
whose combinations would all be held out is now kept in training. All 41
conditions are trained (macro-F1 0.8165); burn injury has no held-out cases.
See the [card](model_cards/condition_ranker.md).

## Interview: answers already in the note, and cholera

The interview now reads the stool count, fever pattern and chills from the
note instead of asking again, and keeps asking (up to the longer limit of
eight) while a dangerous cause is still in the top two after the usual five
questions. On the 137 vignettes: right cause first 92% → 95%, cholera 1 of 4
→ 4 of 4, malaria 3 of 5 → 4 of 5.

## Voice: a danger screen first

On synthetic speech the transcript alone missed 7 of 15 emergencies, because
recognition errors fall on the words that matter. A voice note now always
gets one yes/no question about every danger sign first. Missed emergencies
after the interview: 0 of 15. See the [voice card](model_cards/voice.md).
