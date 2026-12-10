"""Create synthetic question-answer training rows from the disease corpus.

The rows teach ranking and language variation. They are written twice over:

* to ``data/triage/global_question_dataset.csv`` - the research corpus used
  for training and offline evaluation;
* to ``backend/app/ai/artifacts/global_question_dataset.csv`` - the copy the
  running service reads, because a deployment cannot rebuild a dataset at
  request time.

The runtime asks a generated question only about a symptom the lexicon can
name, so the corpus is paired with an explicit symptom mapping at serving
time (see ``backend/app/ai/generated_questions.py``). The runtime still
applies the audited safety priority order before any learned ranking signal.
"""

from __future__ import annotations
import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/real/bangla_disease_symptoms.csv"
OUT = ROOT / "data/triage/global_question_dataset.csv"
ARTIFACT_OUT = ROOT / "backend/app/ai/artifacts/global_question_dataset.csv"
SEED = 20261209
Q_TEMPLATES = {
    "bn": ["আপনার কি {symptom} আছে?", "{symptom} কতদিন ধরে হচ্ছে?", "{symptom} কি বাড়ছে?"],
    "bl": ["apnar ki {symptom} ache?", "{symptom} koto din dhore?", "{symptom} ki barche?"],
    "en": [
        "Do you have {symptom}?",
        "How long have you had {symptom}?",
        "Is the {symptom} getting worse?",
    ],
}
YES = {"bn": "হ্যাঁ", "bl": "yes ache", "en": "yes"}
NO = {"bn": "না", "bl": "nai", "en": "no"}


def translit(s):
    return (
        s.replace("া", "a")
        .replace("ি", "i")
        .replace("ী", "i")
        .replace("ু", "u")
        .replace("ে", "e")
        .replace("ো", "o")
        .replace("ং", "ng")
    )


def main():
    rng = random.Random(SEED)
    grouped = {}
    with SOURCE.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            grouped.setdefault(row["disease_bn"], set()).update(row["symptoms_bn"].split("|"))
    rows = []
    for disease, symptoms in grouped.items():
        # A set iterates in an order that depends on the interpreter's hash
        # seed, so the same corpus came out in a different order on every run.
        # The order reaches the patient: the index keeps the first entry per
        # language, so a symptom shared by several diseases inherited
        # whichever disease happened to be written first. Sorting makes the
        # file reproducible and the tag it carries stable.
        for symptom in sorted(symptoms):
            for lang in ("bn", "bl", "en"):
                for template in Q_TEMPLATES[lang]:
                    shown = symptom if lang == "bn" else translit(symptom)
                    rows.append(
                        {
                            "disease": disease,
                            "symptom": symptom,
                            "language": lang,
                            "question": template.format(symptom=shown),
                            "positive_answer": YES[lang],
                            "negative_answer": NO[lang],
                            "synthetic": "true",
                        }
                    )
    rng.shuffle(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    # The running service reads the corpus from the artifacts directory, so
    # the same rows are written there. A deployment cannot rebuild a dataset
    # at request time.
    ARTIFACT_OUT.parent.mkdir(parents=True, exist_ok=True)
    with ARTIFACT_OUT.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print(f"diseases={len(grouped)} rows={len(rows)} -> {OUT}")
    print(f"runtime copy -> {ARTIFACT_OUT}")


if __name__ == "__main__":
    main()
