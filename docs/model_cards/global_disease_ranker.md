# Model Card — Discovery Ranker (85 diseases)

**Task** Read a free-text note in Bangla, Banglish, English or a mix, and
suggest which of 85 named diseases it most resembles. Most of the 85 are not
among the 41 conditions the app reasons about, so this answers a different
question: "what else could this be worth asking a doctor about".

**Role** Discovery only. Its suggestions appear in a separate, clearly
labelled tier. It never changes the triage level, the red flags or the
differential.

**Architecture** TF-IDF word n-grams plus character n-grams, then logistic
regression (`ml/train_global_disease_ranker.py`). A temperature of 0.75 fitted
on validation calibrates the probabilities.

**Training data** 42,500 synthetic rows built from a public Bangla
disease-symptom association set, written in four language styles with typing
noise. Split by a hash of the symptom combination: train 34,257, validation
4,202, test 4,041.

**Metrics (held-out test)**

| measure | value |
|---|---|
| macro-F1 | 0.7915 |
| hard negatives, top-1 (2,000 rows) | 0.831 |
| unseen wording, top-1 / top-3 (778 cases) | 0.81–0.84 / 0.93–0.95 by language |

The hard-negative test checks that the model discriminates rather than
always ranking a common disease first. Its typical failure is a vague note
("body ache") pulled towards malaria; those examples are listed in
`global_disease_ranker_metrics.json`.

**Limitations** Synthetic text from a public association table, not real
notes; the table's disease-symptom links have not been reviewed by a
clinician. Not clinically validated.
