# Model Card — Dialogue Rankers (next question, answer focus)

**Task** Two small text models used by the conversational interview:

- **question ranker**: given the note, the confirmed symptoms, age, duration
  and the answers so far, suggest which follow-up topic to raise next;
- **answer ranker**: when the symptoms span several body systems (say a cough
  and diarrhoea), choose which group the explanation in the response leads
  with (breathing, digestion, fever and so on).

**Role** Advisory. The questions themselves, their order and the safety
questions come from the reviewed question bank and the smart-question
planner (`app/ai/follow_up.py`, `app/ai/smart_questions.py`). The question
ranker only breaks ties between knowledge-base questions that are equally
useful, only when it is at least 35% confident, and never reorders a question
that could change the urgency. The answer ranker only orders symptoms the
patient already reported; it is skipped for emergencies and cannot add a
finding.

**Architecture** TF-IDF word (1–2) and character (2–4) n-grams, then a
logistic-loss SGD classifier for each ranker (`ml/train_dialogue_rankers.py`).

**Training data** 107,619 synthetic dialogue turns across 308 clinical groups,
evenly split over Bangla, Banglish, English and mixed text. Split by the full
initial symptom set, with separate held-out language templates: train 85,093,
test 22,526.

**Metrics (held-out test)**

| ranker | accuracy | top-3 | macro-F1 | majority baseline |
|---|---|---|---|---|
| question | 0.848 | 0.958 | 0.419 | 0.510 |
| answer | 0.841 | 0.993 | 0.737 | 0.143 |

Accuracy is within 0.01 across the four language styles for both rankers. The
question ranker's low macro-F1 means rare topics are seldom suggested first;
the planner covers them.

**Limitations** Synthetic conversations only. Real replies are shorter, more
ambiguous and more often off-topic. Not clinically validated.
