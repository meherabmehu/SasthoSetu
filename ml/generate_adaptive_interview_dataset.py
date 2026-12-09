"""Create a large Bangladesh-context, multilingual interview corpus.

This is a synthetic development/evaluation corpus, not a substitute for
clinician-labelled patient records. Rows contain a presentation, a candidate
question, and an answer that would add or withhold a canonical symptom. The
runtime uses the audited question bank; this corpus is used to regression-test
language coverage and later fine-tune a ranking model when labelled data is
available.
"""

from __future__ import annotations

import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "triage" / "adaptive_followup_dataset.csv"
SEED = 20261208
N = 24000

PROFILES = {
    "dengue": {
        "symptoms": ["fever", "body_ache", "headache"],
        "questions": [
            ("dengue_warning_abdomen", "yes", "no"),
            ("hydration_urine", "yes", "no"),
            ("dengue_body_ache", "yes", "no"),
        ],
    },
    "typhoid": {
        "symptoms": ["fever", "abdominal_pain", "headache"],
        "questions": [
            ("typhoid_gut", "yes", "no"),
            ("food_water_exposure", "yes", "no"),
            ("fever_pattern", "yes", "no"),
        ],
    },
    "respiratory": {
        "symptoms": ["fever", "cough", "sore_throat"],
        "questions": [
            ("cough_duration", "3 days", "1 day"),
            ("cough_features", "yes", "no"),
            ("breathing_severity", "yes", "no"),
        ],
    },
    "cardiac": {
        "symptoms": ["chest_pain"],
        "questions": [
            ("chest_onset", "yes", "no"),
            ("chest_associated", "yes", "no"),
            ("medical_risk", "yes", "no"),
        ],
    },
    "gastro": {
        "symptoms": ["diarrhea", "vomiting", "abdominal_pain"],
        "questions": [
            ("diarrhea_severity", "6", "1"),
            ("diarrhea_dehydration", "yes", "no"),
            ("food_water_exposure", "yes", "no"),
        ],
    },
}

SURFACES = {
    "bn": {
        "fever": "জ্বর",
        "body_ache": "শরীর ব্যথা",
        "headache": "মাথা ব্যথা",
        "abdominal_pain": "পেট ব্যথা",
        "cough": "কাশি",
        "sore_throat": "গলা ব্যথা",
        "chest_pain": "বুকে ব্যথা",
        "diarrhea": "পাতলা পায়খানা",
        "vomiting": "বমি",
    },
    "bl": {
        "fever": "jor",
        "body_ache": "shorir betha",
        "headache": "matha betha",
        "abdominal_pain": "pet betha",
        "cough": "kashi",
        "sore_throat": "gola betha",
        "chest_pain": "buke betha",
        "diarrhea": "patla paykhana",
        "vomiting": "bomi",
    },
    "en": {
        "fever": "fever",
        "body_ache": "body ache",
        "headache": "headache",
        "abdominal_pain": "abdominal pain",
        "cough": "cough",
        "sore_throat": "sore throat",
        "chest_pain": "chest pain",
        "diarrhea": "diarrhoea",
        "vomiting": "vomiting",
    },
}


def main() -> None:
    rng = random.Random(SEED)
    rows = []
    languages = ["bn", "bl", "en", "mixed"]
    for _ in range(N):
        disease, profile = rng.choice(list(PROFILES.items()))
        language = rng.choices(languages, weights=[0.4, 0.25, 0.2, 0.15])[0]
        lang = rng.choice(["bn", "bl", "en"]) if language == "mixed" else language
        symptoms = rng.sample(profile["symptoms"], rng.randint(1, len(profile["symptoms"])))
        text = (
            " ও ".join(SURFACES[lang][s] for s in symptoms)
            if lang == "bn"
            else " and ".join(SURFACES[lang][s] for s in symptoms)
        )
        question_id, positive, negative = rng.choice(profile["questions"])
        answer = positive if rng.random() < 0.5 else negative
        rows.append(
            {
                "text": text,
                "language": language,
                "context": disease,
                "question_id": question_id,
                "answer": answer,
                "expected_action": "ask_next" if rng.random() < 0.8 else "triage_now",
            }
        )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} rows to {OUT}")


if __name__ == "__main__":
    main()
