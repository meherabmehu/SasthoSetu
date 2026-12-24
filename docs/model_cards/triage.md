# Model Card — BanglaMed Triage Classifier v1.3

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

**Decision rule** The most likely level is not taken as the answer. Sending
an urgent case home costs far more than an extra visit, so a higher level is
chosen whenever the probability of that level *or above* reaches a threshold:
0.30 for emergency, 0.20 for urgent and 0.20 for see-a-doctor. The thresholds
minimise four times the under-triage plus the over-triage, on a validation
split with a model fitted on the training split only, and must keep macro-F1
at least as high as taking the most likely level. They are stored in
`triage_decision.json` and read at serving time (`app/ai/triage_decision.py`).

**Metrics (held-out test, n=2,523)**
| metric | cautious rule (served) | most likely level |
|---|---|---|
| macro-F1 | 0.9377 | 0.9469 |
| accuracy | 0.9223 | — |
| cases rated less urgent than the label | **36** | 97 |
| of which urgent or emergency rated lower | 28 | 65 |
| cases rated more urgent than the label | 160 | 64 |
| L5 recall (model alone) | 1.0000 | 1.0000 |
| errors spanning ≥3 severity bands | 0 | 0 |

The rule gives up about one point of macro-F1 to cut under-triage by almost
two thirds. No case is misclassified by three or more bands, so the model never
confuses self-care with an emergency. The level of any matched condition rule
is a floor under the model, and the response says whether it applied
(`rule_floor_applied`), alongside the model's own most likely level
(`ml_most_likely_level`).

Retraining is gated: a new artifact is promoted only if macro-F1 holds within
0.01, emergency recall does not fall at all, and under-triage does not rise.
A rejected candidate is rolled back together with its thresholds and metrics.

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
the training text itself is still generated. Lexicon covers 59 symptoms; out-of-lexicon
complaints fall back to model text features. Not a diagnostic device; outputs
carry a bilingual disclaimer. Clinical validation is required before any
real-world triage use.
