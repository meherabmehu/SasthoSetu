"""Generate a condition-focused multilingual corpus from the project KB.

This deliberately does not put the disease name in the input text. Examples
are composed from the supporting and excluding symptoms already used by the
transparent differential engine, so the corpus cannot drift from runtime
vocabulary. It is synthetic development data, not clinical evidence.
"""

from __future__ import annotations

import csv
import gzip
import io
import random
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.ai.conditions import CONDITIONS  # noqa: E402
from app.ai.lexicon import SYMPTOMS  # noqa: E402

OUT = ROOT / "data" / "triage" / "condition_multilingual_dataset.csv"
SEED = 20261209
ROWS_PER_CONDITION = 3000
BASELINE_ROWS_PER_CONDITION = 900
LANGS = ("bn", "bl", "en", "mixed")
CONNECTORS = {
    "bn": [" ও ", " সাথে ", ", "],
    "bl": [" ar ", " sathe ", ", "],
    "en": [" and ", " with ", ", "],
}
FILLERS = {
    "bn": ["আমার", "দয়া করে বলুন", "হঠাৎ করে"],
    "bl": ["amar", "please bolen", "hotat kore"],
    "en": ["I have", "please help", "it started with"],
}


def surface(rng: random.Random, symptom: str, lang: str) -> str:
    forms = (
        SYMPTOMS.get(symptom, {}).get(lang)
        or SYMPTOMS.get(symptom, {}).get("en")
        or [symptom.replace("_", " ")]
    )
    return rng.choice(forms)


def make_text(rng: random.Random, symptoms: list[str], lang: str) -> str:
    if lang == "mixed":
        parts = [surface(rng, s, rng.choice(("bn", "bl", "en"))) for s in symptoms]
        connector = rng.choice(sum(CONNECTORS.values(), []))
        lead = rng.choice(sum(FILLERS.values(), []))
    else:
        parts = [surface(rng, s, lang) for s in symptoms]
        connector = rng.choice(CONNECTORS[lang])
        lead = rng.choice(FILLERS[lang])
    duration = rng.choice(["", " for 2 days", " for one week", " since yesterday", " কয়েকদিন ধরে"])
    if lang == "bn":
        duration = rng.choice(["", " দুই দিন ধরে", " এক সপ্তাহ ধরে", " গতকাল থেকে", " কয়েকদিন ধরে"])
    if lang == "bl":
        duration = rng.choice(["", " dui din dhore", " ek shoptaho dhore", " gotokal theke"])
    text = f"{lead} {connector.join(parts)}{duration}".strip()
    if rng.random() < 0.18:
        text = text.replace(", ", " ")
    if rng.random() < 0.15:
        text += rng.choice([" please", " একটু দেখেন", " ektu help"])
    return text


def generate(*, augmented: bool) -> list[dict]:
    rng = random.Random(SEED)
    rows: list[dict] = []
    for condition, entry in CONDITIONS.items():
        supporting = entry.get("supporting") or {}
        excluding = set(entry.get("excluding") or ())
        available = [s for s in supporting if s in SYMPTOMS and (not augmented or s not in excluding)]
        if not available:
            continue
        required = sorted(set(entry.get("required") or ()) & set(available))
        excluded_in_legacy = [s for s in entry.get("excluding", ()) if s in SYMPTOMS]
        for _ in range(ROWS_PER_CONDITION if augmented else BASELINE_ROWS_PER_CONDITION):
            lang = rng.choices(LANGS, weights=[0.40, 0.25, 0.20, 0.15])[0]
            if augmented:
                count = 1 if rng.random() < 0.15 else rng.randint(min(2, len(available)), min(5, len(available)))
            else:
                count = rng.randint(1, min(4, len(available)))
            symptoms = rng.sample(available, count)
            if augmented and required and not set(symptoms).intersection(required):
                symptoms[0] = rng.choice(required)
            elif not augmented and excluded_in_legacy and rng.random() < 0.12:
                symptoms.append(rng.choice(excluded_in_legacy))
            rows.append(
                {
                    "text": make_text(rng, symptoms, lang),
                    "language": lang,
                    "condition": condition,
                    "symptoms": "|".join(dict.fromkeys(symptoms)),
                    "source": "augmented" if augmented else "legacy",
                    "split": "train"
                    if len(rows) % 10 < 8
                    else ("val" if len(rows) % 10 == 8 else "test"),
                }
            )
    rng.shuffle(rows)
    return rows


def main() -> None:
    rows = generate(augmented=False) + generate(augmented=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    with OUT.with_suffix(".csv.gz").open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
    print(f"conditions={len({r['condition'] for r in rows})} rows={len(rows)} -> {OUT}")


if __name__ == "__main__":
    main()
