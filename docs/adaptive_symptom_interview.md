# Adaptive symptom interview

SasthoSetu now treats a first symptom as the start of an interview, not as a
diagnosis. The same question engine accepts typed text, a voice transcript,
canonical observations from an image screen, an imported record, or form data.
It ranks unanswered questions by safety first and information gain second.

## Runtime flow

1. Normalize the input into the shared symptom vocabulary.
2. Ask presentation-specific questions. A fever presentation receives fever,
   dengue, hydration, and enteric-fever questions; a chest-pain presentation
   receives cardiac red-flag questions instead.
3. Carry answers forward by stable question id, so answered questions are not
   repeated.
4. Run the existing deterministic red-flag layer, transparent differential,
   evidence retrieval, and ML severity model.
5. Keep the output as decision support. It never confirms a disease and never
   lets an LLM downgrade an emergency route.

The API is `POST /v1/triage/follow-up` and accepts `symptoms`, `answers`,
`observed_symptoms`, `modality` (`text`, `voice`, `image`, `record`, or
`form`), and a question limit. The browser symptom flow calls it before
creating a triage session.

## Clinical grounding

The initial bank covers dengue warning signs (severe abdominal pain, repeated
vomiting, bleeding, hydration and urine), enteric fever patterns (prolonged or
gradually rising fever, abdominal symptoms, constipation/diarrhoea, exposure),
respiratory danger, cardiac danger, dehydration, pregnancy, and major
co-morbidities. These are screening questions, not diagnostic criteria.

References used when designing the bank:

* WHO dengue Q&A: https://www.who.int/news-room/questions-and-answers/item/dengue-and-severe-dengue
* CDC dengue clinical care: https://www.cdc.gov/dengue/hcp/clinical-care/
* WHO typhoid fact sheet: https://www.who.int/news-room/fact-sheets/detail/typhoid/
* CDC typhoid clinical guidance: https://www.cdc.gov/typhoid-fever/hcp/clinical-guidance/index.html

## Data and training

`ml/generate_adaptive_interview_dataset.py` creates 24,000 reproducible
Bangla, Banglish, English, and code-switched development rows. They exercise
Bangladesh-relevant fever, dengue, typhoid, respiratory, cardiac, and
gastrointestinal pathways. They are synthetic regression data, not patient
records and not a substitute for clinician-labelled local cases. The existing
triage classifier was regenerated from the multilingual corpus and evaluated
with a held-out split; the deterministic interview bank remains the safety
authority until a clinician-reviewed question-ranking dataset is available.
