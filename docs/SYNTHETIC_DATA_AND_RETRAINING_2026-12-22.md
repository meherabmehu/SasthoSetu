# Synthetic data and model retraining — 22 December 2026

SasthoSetu's models are trained models, not calls to a hosted language model.
Some have public real data behind them; others have no public dataset in Bangla
or for Bangladesh, so they are trained on generated data. This note records
which is which, what was strengthened on this date, and how each change was
measured.

## Where the training data comes from

| Model | Training data | Why |
|---|---|---|
| Seven imaging screens | Public image collections (HAM10000, DermNet, PAD-UFES-20, MSLD, chest X-ray, TB, retina, oral) | Real data exists and is used. Not regenerated. |
| Triage classifier | Generated Bangla, Banglish, English and mixed notes, plus Bangla notes built from real NHAMCS emergency-department visits | No public labelled Bangla triage corpus exists |
| Condition ranker | Generated symptom sets for 40 conditions | No public Bangladeshi symptom-to-condition records |
| Discovery ranker | Generated text from a public Bangla disease–symptom association table (85 diseases) | The public table has symptom lists only, no patient wording |
| Image quality screen | Real clinical images with generated defects (dark, washed out, low contrast, blur, pixelation) | No public set of unusable medical phone photos |
| Surge forecaster, surveillance | Generated bed logs and weekly case counts | Live hospital and district feeds are not public |

## What changed

### Discovery ranker: rebuilt corpus

The earlier generator copied the source identifiers into the text, so 89% of
rows read "শরীর_ব্যথা" with an underscore. Its letter-by-letter
transliteration produced mixed-script fragments such as "ফuskuড়i", and 54% of
rows were exact duplicates. The corpus had no English.

The new generator writes each of the 165 symptoms from a hand-written gloss
table (`ml/global_symptom_glosses.py`) in Bangla, Banglish or English, frames
many rows as a sentence, adds durations and the shared typing and speech
noise, and keeps only distinct rows. The ranker now uses word and character
features.

`ml/evaluate_global_discovery.py` writes the 778 held-out symptom combinations
with sentence frames the generator never uses. Top-1 accuracy:

| Wording | Before | After |
|---|---|---|
| Bangla | 76.1% | 80.9% |
| Banglish | 24.4% | 83.4% |
| English | 5.5% | 82.9% |
| Mixed | 34.7% | 83.6% |

Top-3 accuracy is now 93–95% in every language, with and without typing
errors. Serving also applied no calibration before: the temperature fitted on
validation data was stored but `predict_proba` ignored it. Discovery now
applies it and reports the served model version.

### Condition ranker: trained on incomplete and noisy symptom sets

On complete symptom sets the ranker already matched the best possible score
for the data (0.935 top-1 against a ceiling of 0.935), so more training on the
same rows could not help. Patients, however, leave symptoms out and add
unrelated ones. Every training row now also appears once with one symptom
missing and once with an unrelated symptom added, at half weight. With one
unrelated symptom, top-1 rose from 0.807 to 0.822 and calibrated log-loss
improved from 0.213 to 0.200. A small neural network did worse on both counts
and was not adopted.

### Image quality screen: scoring rule

An image was rejected only if one defect class alone reached 0.96. With five
defect types sharing the probability, most unusable photographs never did:
about 40% were caught. The screen now rejects on the total defect probability.

| | Before | After |
|---|---|---|
| Generated defects caught | 37–44% | 98–99% |
| False rejects, generated test set | 0% | 0% |
| False rejects, 2,700 clean real images from collections the screen never saw | 0% | 0.37% overall; skin 0.67%, smartphone photos 0%, X-ray, retina and mouth 0% |

The threshold has a floor of 0.8 because the validation threshold alone
rejected up to 2% of clean web images on white backgrounds. The screen
retrains from the committed feature table with
`python ml/train_synthetic_imaging.py --from-features`.

### Triage: extraction fixes and a rebuilt corpus

A stress test applied wording the corpus never uses to 1,200 held-out notes
(unrelated context, reordered clauses, no punctuation, repeated phrases,
emoji, greetings). It found two extraction faults:

- A stutter, "শ্বাস নিতে পারছে নিতে পারছে না", lost the breathlessness, so an
  emergency was triaged as level 2. Repeated word runs are now collapsed
  before matching.
- Typed without a comma, the "না" inside constipation ("পায়খানা হয় না")
  also negated "cant see clearly" in the previous clause. A negation word
  inside another symptom's own wording no longer reaches its neighbours.

The local triage corpus had also been built before the December lexicon
changes, so 638 rows carried outdated symptom labels. It was rebuilt and the
model retrained.

| | Before | After |
|---|---|---|
| Test macro-F1 | 0.9435 | 0.9464 |
| Test accuracy | 93.0% | 93.5% |
| Predictions below the reference level | 112 of 2,490 | 100 of 2,523 |
| Emergency recall | 1.0 | 1.0 |
| Emergency recall under all six stress perturbations | 0.971 at worst | 1.0 |
| Cases two or more levels too low under stress | 2 | 0 |

## Limits

Generated data teaches the models how patients phrase things and which
symptoms go together, as far as the generators describe it. Scores on
generated test sets measure agreement with those generators, not clinical
accuracy. The deterministic red-flag rules remain the safety authority, and
none of these models is clinically validated. Real patient notes, reviewed by
clinicians, are still needed before any clinical claim.
