# -*- coding: utf-8 -*-
"""Augment the public 85-disease Bangla association set for broad coverage.

Rows remain clearly marked as synthetic/augmented. They expand language and
spoken phrasing for discovery and retrieval; they are not promoted to a
diagnostic label without clinician review.

What changed in this version
----------------------------
The first generator joined the raw source identifiers, so 89% of rows read
like "শরীর_ব্যথা ও chulkani": underscores no patient types, and a
letter-by-letter transliteration that left mixed-script fragments such as
"ফuskuড়i". More than half of the rows were exact duplicates. On text
written the way patients write, the ranker trained on it lost two points of
top-1 accuracy before any other noise was added.

This version writes each symptom the way it is said, from the hand-written
glosses in ``global_symptom_glosses.py``, in Bangla, Banglish, English or a
mix. It frames many rows as a sentence, adds a duration now and then, applies
the shared typing and speech noise from ``synthetic_variation.py``, and keeps
only distinct rows. The ``symptoms`` column still carries the source
identifiers, so the grouped split is unchanged.
"""
from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from global_symptom_glosses import GLOSSES, clean_symptom  # noqa: E402
from synthetic_variation import add_spoken_hesitation, typo_noise  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "real" / "bangla_disease_symptoms.csv"
OUT = ROOT / "data" / "triage" / "global_disease_augmented.csv"
SEED = 20261209
ROWS_PER_DISEASE = 500
ATTEMPTS_PER_DISEASE = 4000

LANGUAGES = ["bn", "bl", "en", "mixed"]
LANGUAGE_WEIGHTS = [0.32, 0.30, 0.18, 0.20]

JOINERS = {
    "bn": [" ও ", ", ", " আর ", " এবং ", " সাথে "],
    "bl": [" ar ", ", ", " o ", " and ", " er shathe "],
    "en": [" and ", ", ", " with ", " plus "],
}
JOINERS["mixed"] = JOINERS["bn"] + JOINERS["bl"]

# Sentence frames used for training. The evaluation in
# ``evaluate_global_discovery.py`` uses a separate set of frames that never
# appear here, so its score measures wording the model has not seen.
FRAMES = {
    "bn": [
        "আমার {s} হচ্ছে", "{s} হয়েছে", "কয়েকদিন ধরে {s}", "আমার {s}, কী করব?",
        "{s} নিয়ে খুব কষ্টে আছি", "ডাক্তার সাহেব, {s}", "{s} সমস্যা হচ্ছে",
        "বাচ্চার {s}", "মায়ের {s} হচ্ছে",
    ],
    "bl": [
        "amar {s} hocche", "{s} hoyeche", "koydin dhore {s}", "amar {s}, ki korbo?",
        "{s} niye khub koshte achi", "doctor saheb, {s}", "{s} problem hocche",
        "bacchar {s}", "ammur {s} hocche",
    ],
    "en": [
        "I have {s}", "having {s}", "for a few days {s}", "{s}, what should I do?",
        "suffering from {s}", "doctor, {s}", "my child has {s}", "my mother has {s}",
    ],
}
FRAMES["mixed"] = FRAMES["bn"] + FRAMES["bl"]

DURATIONS = {
    "bn": ["২ দিন ধরে", "এক সপ্তাহ ধরে", "গতকাল থেকে", "৩ দিন ধরে", "অনেক দিন ধরে"],
    "bl": ["2 din dhore", "ek shoptaho dhore", "gotokal theke", "3 din dhore", "onek din dhore"],
    "en": ["for 2 days", "for a week", "since yesterday", "for 3 days", "for a long time"],
}
DURATIONS["mixed"] = DURATIONS["bn"] + DURATIONS["bl"]


def surface(symptom: str, lang: str, rng: random.Random) -> str:
    """How a patient writing in ``lang`` names one source symptom."""
    bangla = clean_symptom(symptom)
    english, banglish = GLOSSES[bangla]
    if lang == "mixed":
        lang = rng.choice(["bn", "bl", "en"])
    return {"bn": bangla, "bl": banglish, "en": english}[lang]


def compose(chosen: list[str], lang: str, rng: random.Random) -> str:
    joiner = rng.choice(JOINERS[lang])
    phrase = joiner.join(surface(symptom, lang, rng) for symptom in chosen)
    if rng.random() < 0.65:
        phrase = rng.choice(FRAMES[lang]).format(s=phrase)
    if rng.random() < 0.30:
        duration = rng.choice(DURATIONS[lang])
        phrase = f"{duration} {phrase}" if rng.random() < 0.5 else f"{phrase} {duration}"
    roll = rng.random()
    if roll < 0.15:
        phrase = typo_noise(phrase, rng)
    elif roll < 0.25:
        phrase = add_spoken_hesitation(phrase, rng)
    return phrase


def main() -> None:
    rng = random.Random(SEED)
    grouped: dict[str, list[str]] = {}
    with SOURCE.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            grouped.setdefault(row["disease_bn"], []).extend(row["symptoms_bn"].split("|"))

    rows = []
    for disease, symptoms in grouped.items():
        symptoms = list(dict.fromkeys(s for s in symptoms if s.strip()))
        seen: set[str] = set()
        for _ in range(ATTEMPTS_PER_DISEASE):
            if len(seen) >= ROWS_PER_DISEASE:
                break
            count = rng.randint(1, min(5, len(symptoms)))
            chosen = rng.sample(symptoms, count)
            lang = rng.choices(LANGUAGES, weights=LANGUAGE_WEIGHTS, k=1)[0]
            text = compose(chosen, lang, rng)
            if text in seen:
                continue
            seen.add(text)
            rows.append(
                {
                    "text": text,
                    "language": lang,
                    "label": disease,
                    "symptoms": "|".join(sorted(set(chosen))),
                    "source": "public_bangla_assoc_augmented",
                    "synthetic": "true",
                }
            )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"diseases={len(grouped)} rows={len(rows)} -> {OUT}")


if __name__ == "__main__":
    main()
