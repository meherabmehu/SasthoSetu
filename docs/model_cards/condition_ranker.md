# Model Card — Likely-Cause Ranker (41 conditions)

**Task** Given the symptoms the interview has established (from the note and
from the answers to follow-up questions), rank the 41 conditions in the
knowledge base by how well they fit. The patient sees the top few as
"possible causes", never as a diagnosis.

**Role** Advisory. The deterministic red-flag rules and the transparent
differential (`app/ai/differential.py`) stay the safety authority. The ranker
may reorder candidates the differential already produced and may add others,
but it can never remove one and can never raise or lower a severity.

**Architecture** Multinomial logistic regression on 57 canonical symptom
indicators (`ml/train_condition_ranker.py`). A temperature of 0.75, fitted on
the validation partition, is applied to the logits at serving time, so a
reported 0.8 means roughly 0.8 of such presentations.

**Training data** 159,900 synthetic symptom sets (36,900 base rows and 123,000
augmented rows at sample weight 0.12), plus 175,394 noise-augmented rows in the
training partition only (a symptom dropped or an unrelated one added). Rows are
split by a SHA-256 of the sorted symptom combination, so the same combination
never appears in two partitions: train 126,115, validation 14,156, test 19,629.
A condition whose only combination would fall in validation or test (burn
injury) is kept in training, so every condition can be ranked.

**Metrics (held-out test)**

| measure | value |
|---|---|
| macro-F1 | 0.8165 |
| top-1, complete symptom set | 0.9324 |
| top-3, complete symptom set | 0.9975 |
| top-1, one symptom missing | 0.9126 |
| top-1, one unrelated symptom added | 0.8203 |
| log loss, calibrated | 0.1962 (raw 0.2331) |

**Weak spots** Per-condition recall is reported in
`condition_ranker_metrics.json`. The lowest: mechanical back pain 0.00 and
anaemia 0.00 (both overlap fully with commoner causes on symptoms alone),
appendicitis 0.17 (6 test rows), influenza 0.45, typhoid 0.55, acute
gastroenteritis 0.55 and malaria 0.58. The febrile illnesses look alike on
symptoms alone; the follow-up questions (fever pattern, chills, stool count)
are what separate them, and the interview evaluation
(`smart_question_evaluation.json`) measures that: the right cause is first
for 95% of vignettes after the questions.

**Limitations** Synthetic training data written from textbook presentations,
not real patients. Burn injury has no held-out cases, so its accuracy is not
measured. Not clinically validated.
