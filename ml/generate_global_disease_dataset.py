"""Augment the public 85-disease Bangla association set for broad coverage.

Rows remain clearly marked as synthetic/augmented. They expand language and
spoken phrasing for discovery and retrieval; they are not promoted to a
diagnostic label without clinician review.
"""

from __future__ import annotations
import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "real" / "bangla_disease_symptoms.csv"
OUT = ROOT / "data" / "triage" / "global_disease_augmented.csv"
SEED = 20261209


def transliterate(text: str) -> str:
    table = str.maketrans(
        {
            "া": "a",
            "ি": "i",
            "ী": "i",
            "ু": "u",
            "ূ": "u",
            "ে": "e",
            "ো": "o",
            "ং": "ng",
            "ব": "b",
            "ক": "k",
            "স": "s",
            "ম": "m",
            "ন": "n",
            "র": "r",
            "জ": "j",
            "ল": "l",
            "হ": "h",
            "দ": "d",
            "ত": "t",
            "প": "p",
            "গ": "g",
            "য": "y",
            "শ": "sh",
            "ষ": "sh",
            "চ": "ch",
            "আ": "a",
            "ই": "i",
            "উ": "u",
            "ও": "o",
        }
    )
    return text.translate(table)


def main() -> None:
    rng = random.Random(SEED)
    grouped: dict[str, list[str]] = {}
    with SOURCE.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            grouped.setdefault(row["disease_bn"], []).extend(row["symptoms_bn"].split("|"))
    rows = []
    for disease, symptoms in grouped.items():
        symptoms = list(dict.fromkeys(s for s in symptoms if s))
        for _ in range(500):
            chosen = rng.sample(symptoms, min(len(symptoms), rng.randint(1, min(5, len(symptoms)))))
            lang = rng.choice(["bn", "bl", "mixed"])
            phrase = (
                " ও ".join(chosen)
                if lang == "bn"
                else " ar ".join(transliterate(s) for s in chosen)
            )
            if lang == "mixed":
                phrase = (
                    " ও ".join([chosen[0], transliterate(chosen[-1])])
                    if len(chosen) > 1
                    else chosen[0]
                )
            visible = [chosen[0], chosen[-1]] if lang == "mixed" else chosen
            rows.append(
                {
                    "text": phrase,
                    "language": lang,
                    "label": disease,
                    "symptoms": "|".join(sorted(set(visible))),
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
