# Model Card — BanglaMed Triage Classifier v1.2

**Task** 5-level severity triage of free-text symptom descriptions in Bangla,
Banglish (romanised), English, and code-switched text.

**Architecture** FeatureUnion[TF-IDF word(1,2), TF-IDF char_wb(2,5),
structured clinical features] → LogisticRegression (isotonic-calibrated,
balanced class weights). Selected over LinearSVC (0.905) and RandomForest
(0.710) on validation macro-F1 (0.947).

The structured block supplies symptom indicators, highest symptom acuity,
symptom count, qualifier, duration band, age band and red-flag indicators,
built by the same extractor that runs at serving time so training and inference
cannot diverge. Age in particular arrives as a request field rather than in the
note, so a text-only model is blind to it.

**Training data** 24,379 assembled examples: 6,496 clean synthetic, 16,747
varied synthetic (dialect, colloquial wording, code-switching, ASR noise,
typing noise, negated symptoms, every demographic band) and 1,136 real
emergency-department presentations routed through the symptom lexicon.
Languages: bn 42% / banglish 26% / en 13% / mixed 20%. The corpus is sampled
to the severity prior in `ml/severity_prior.py` and split by symptom
combination, so no test presentation shares a symptom set with a training
one. Generators: `ml/generate_triage_dataset.py`,
`ml/generate_augmented_triage_dataset.py` and `ml/build_bangla_from_real.py`
(seed 42, fully reproducible), assembled by `ml/build_triage_corpus.py`.

**Label contract** Every corpus row's label is re-derived from the finished
text by the same severity rule the serving path uses, rather than carried
over from the generator that wrote the note. A generator that assembled a
note from symptoms the extractor reads differently would otherwise produce a
row whose label contradicts its own text, and the model would learn both
answers for the same presentation. A level-5 row always carries a red flag:
level 5 means one thing, and that the safety layer escalated it. Both
properties are asserted in `backend/tests/test_ai_models.py`.

**Metrics (held-out test, n=2,490)**
| metric | value |
|---|---|
| macro-F1 | 0.9435 |
| accuracy | 0.9301 |
| L5 recall (model alone) | 1.0000 |
| L5 recall (with safety rules) | ~1.0 on rule-covered presentations |
| errors spanning ≥3 severity bands | 0 |

No case is misclassified by three or more bands, so the model never confuses
self-care with an emergency. Remaining error is adjacent-band disagreement.

Retraining is gated: a new artifact is promoted only if macro-F1 holds within
0.01 and emergency recall does not fall at all.

**Safety design** 11 rule-based red-flag overrides run *after* the model and
can only raise severity. Confidence is set to 0.98 on override and the
response carries `safety_override_applied: true`.

**Negation scope** A denial applies to the clause it sits in. "paresthesia
and energy nai" reports one-sided numbness and denies only the fatigue; the
stroke rule still fires. Before the rule existed, a trailing denial cancelled
whichever symptom came first in the note, which silently removed the stroke,
seizure, snake-bite and vomiting-blood red flags from notes that reported
them.

**Limitations** Synthetic corpus: real patient text is noisier (typos,
dialect, mixed scripts). The symptom lexicon has been widened against the real
complaint vocabulary of 9,446 US emergency department visits (NHAMCS 2022),
raising recognition of real clinical phrasings from 45% to 56% of mentions, but
the training text itself is still generated. Lexicon covers 58 symptoms; out-of-lexicon
complaints fall back to model text features. Not a diagnostic device; outputs
carry a bilingual disclaimer. Clinical validation is required before any
real-world triage use.
