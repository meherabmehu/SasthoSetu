# Model Card — Voice Symptom Input

**Task** Turn a spoken description of symptoms, in Bangla or Banglish, into
text that the same interview and triage used for typed notes can read.

**Components**

- **Audio quality gate**: refuses empty, too quiet, clipped, too short or
  too long (over 30 seconds) recordings and asks the patient to record again,
  before anything is transcribed.
- **Speech recognition**: Whisper medium fine-tuned on Bengali
  (`SayedShaun/bengali-whisper-medium-ct2`), run locally through
  faster-whisper. Optional at deployment: where it is not installed the
  endpoint says so and the patient types instead.
- **Danger screen**: a spoken note always gets one yes/no question first,
  asking about every danger sign at once (breathing difficulty, chest pain,
  fits or fainting, vomiting blood or heavy bleeding, snake bite or poisoning,
  very high fever in a child). Recognition errors fall hardest on exactly
  the words that matter, so the interview does not rely on hearing them.

**Evaluation** 33 synthetic clips (text-to-speech, 22 Bangla and 11 Banglish,
15 of them emergencies) in `data/voice/manifest.csv`. The interview is
simulated by answering each question from what the clip's reference text says
(`ml/evaluate_voice.py`).

| measure | transcript alone | after the voice interview |
|---|---|---|
| accepted by the quality gate | 31 of 33 | — |
| word error rate | 0.376 | — |
| symptoms recognised | 64.9% | — |
| severity agrees with the label | 41.9% | 67.7% |
| **emergencies missed** | **7 of 15** | **0 of 15** |
| false emergencies | 0 | 0 |
| rated less urgent than the label | — | 6 |
| median questions asked | — | 2 |

On the transcript alone, recognition loses 7 of the 15 emergencies, all of
them clips whose reference text is triaged correctly. Banglish is the
weakest: none of its 5 emergency clips was recognised from the transcript. The
danger screen brings missed emergencies to zero. Six non-emergency clips are
still rated one level lower than their label.

**Limitations** Synthetic speech, not real patients: real voices, accents,
background noise and phone microphones will do worse than these numbers. The
danger-screen result assumes the patient answers it truthfully. Not
clinically validated.
