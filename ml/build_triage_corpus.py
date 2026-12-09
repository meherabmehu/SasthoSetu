# -*- coding: utf-8 -*-
"""Assemble the final triage corpus and split it without leakage.

What this combines
------------------
Three sources of presentations, in one corpus:

* ``generated`` - the base synthetic corpus: clean, well-formed notes built
  from the lexicon's surface forms.
* ``augmented`` - the varied synthetic corpus: dialect, colloquial wording,
  code-switching, speech-recognition noise, typing mistakes, negated
  symptoms and every demographic band.
* ``nhamcs_bangla`` - real emergency-department presentations, routed
  through the symptom lexicon so they arrive as Bangla and Banglish notes.

The real English rows are read but not trained on: they carry the survey's
own urgency scale, which answers "how fast must this person be seen now that
they are already in an emergency department", not "what should someone at
home do". Mixing the two scales cost 15 points of macro-F1 and collapsed
level-4 recall. They are still used, as vocabulary, by
``ml/extend_lexicon_from_real.py``.

Two things this fixes
---------------------
**The severity prior.** The base corpus was close to uniform across the five
levels, so the model carried a prior no emergency department has. The corpus
is now sampled to the distribution the CDC survey records, with both ends
lifted for the reason set out in ``ml/severity_prior.py``.

**The split.** The base corpus was split by row index, which meant 98.5% of
the test rows shared an exact symptom combination with a training row. A
score measured that way mostly reports memorisation. The split here is
**grouped**: every row sharing a symptom combination lands in the same
partition, so the test set measures the model on presentations it has not
seen.

    python ml/build_triage_corpus.py

Output: data/triage/symptom_triage_dataset.csv
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "ml"))

from app.ai.extraction import extract  # noqa: E402
from app.ai.lexicon import SYMPTOMS  # noqa: E402
from app.ai.safety import check_red_flags  # noqa: E402

from severity_prior import describe as describe_prior  # noqa: E402
from severity_prior import resample_to_prior  # noqa: E402
from severity_rules import severity_for  # noqa: E402

# The base acuity of every symptom the lexicon knows, for the severity rule.
SYMPTOM_LEVELS = {name: entry["level"] for name, entry in SYMPTOMS.items()}

GENERATED = ROOT / "data" / "triage" / "triage_clean_dataset.csv"
AUGMENTED = ROOT / "data" / "triage" / "triage_augmented_dataset.csv"
REAL = ROOT / "data" / "real" / "nhamcs_ed_triage.csv"
BANGLA_REAL = ROOT / "data" / "real" / "bangla_from_nhamcs.csv"

# The assembled corpus is written to its own file. Writing it over the clean
# corpus destroyed the clean corpus, and the trainer - which reads
# symptom_triage_dataset.csv - then found nothing to train on.
OUT = ROOT / "data" / "triage" / "symptom_triage_dataset.csv"

SEED = 42

# The share of the final corpus each source contributes. The varied corpus
# is the largest because it is the one that reflects how patients actually
# write; the clean corpus is kept for its lexical breadth; the real rows
# are kept because they are the only real presentations available.
SOURCE_SHARES = {
    "generated": 0.30,
    "augmented": 0.52,
    "nhamcs_bangla": 0.18,
}

FIELDNAMES = [
    "text", "language", "input_channel", "register", "variations",
    "symptoms", "negated_symptoms", "duration_days", "qualifier",
    "age", "age_band", "triage_level", "split", "source",
]


def _group_key(row: dict) -> str:
    """The grouping key for a row: the symptom set it presents.

    Rows that present the same symptoms belong to the same partition. The
    key is taken from what the runtime extractor finds in the text, not from
    the corpus's own symptom column, because the extractor is what decides
    the label at serving time.
    """
    found = extract(str(row.get("text", ""))).symptoms
    if found:
        return "|".join(sorted(set(found)))
    return f"raw:{row.get('symptoms', '')}"


def _bucket(key: str) -> int:
    """A deterministic partition for a grouping key."""
    return int(hashlib.sha256(key.encode("utf-8")).hexdigest(), 16) % 10


def _load_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _run(script: str) -> None:
    subprocess.run(
        [sys.executable, str(ROOT / "ml" / script)],
        check=True,
    )


def _load_real() -> list[dict]:
    """Real emergency-department rows, read for vocabulary only."""
    if not REAL.exists():
        print(f"  {REAL.relative_to(ROOT)} is missing - "
              "run ml/fetch_real_data.py first")
        return []

    rows = []
    with REAL.open(encoding="utf-8") as handle:
        for record in csv.DictReader(handle):
            level = record.get("severity_level", "").strip()
            if level not in {"1", "2", "3", "4", "5"}:
                continue
            reasons = [
                record.get("reason_1", ""),
                record.get("reason_2", ""),
                record.get("reason_3", ""),
            ]
            note = " ".join(r for r in reasons if r.strip())
            if not note:
                continue
            found = extract(note).symptoms
            rows.append({
                "text": note,
                "language": "en",
                "symptoms": "|".join(found),
                "triage_level": int(level),
                "source": "nhamcs",
            })
    return rows


def _normalise(row: dict, source: str) -> dict:
    """Give every row the same shape, whatever it came from."""
    text = str(row.get("text", ""))
    extracted = extract(text)
    symptoms = row.get("symptoms") or ""
    if not symptoms:
        symptoms = "|".join(extracted.symptoms)

    age = row.get("age", "")
    if age in (None, "", "nan"):
        age = ""

    duration = row.get("duration_days", "")
    if duration in (None, "", "nan"):
        duration = ""

    # The label is re-derived from what the runtime extractor sees in the
    # finished text, not carried over from the generator. A generator that
    # assembled a note from symptoms the extractor reads differently produced
    # a row whose label contradicted its own text, and the model then learned
    # from both. Re-deriving here makes the corpus agree with the serving
    # path by construction.
    level = severity_for(
        extracted.symptoms,
        int(age) if age not in ("", None) else None,
        row.get("qualifier") if row.get("qualifier") in ("severe", "mild") else None,
        int(duration) if duration not in ("", None) else None,
        symptom_levels=SYMPTOM_LEVELS,
        red_flag_check=check_red_flags,
    )

    return {
        "text": text,
        "language": row.get("language", "") or "",
        "input_channel": row.get("input_channel", "") or "",
        "register": row.get("register", "") or "",
        "variations": row.get("variations", "") or "",
        "symptoms": symptoms,
        "negated_symptoms": row.get("negated_symptoms", "") or "",
        "duration_days": duration,
        "qualifier": row.get("qualifier", "") or "",
        "age": age,
        "age_band": row.get("age_band", "") or "",
        "triage_level": level,
        "source": source,
    }


def main() -> None:
    rng = random.Random(SEED)

    print("=== Clean synthetic corpus")
    _run("generate_triage_dataset.py")

    print("\n=== Varied synthetic corpus")
    _run("generate_augmented_triage_dataset.py")

    pools: dict[str, list[dict]] = {}

    generated = [_normalise(row, "generated") for row in _load_csv(GENERATED)]
    print(f"  clean synthetic rows: {len(generated):,}")
    pools["generated"] = generated

    augmented = [_normalise(row, "augmented") for row in _load_csv(AUGMENTED)]
    print(f"  varied synthetic rows: {len(augmented):,}")
    pools["augmented"] = augmented

    real = [_normalise(row, "nhamcs_bangla") for row in _load_csv(BANGLA_REAL)]
    print(f"  real Bangla/Banglish presentations: {len(real):,}")
    pools["nhamcs_bangla"] = real

    # The English survey rows are read so the vocabulary extension can use
    # them, but they are never trained on.
    english = _load_real()
    print(f"  real English (vocabulary only, not trained on): {len(english):,}")

    if not any(pools.values()):
        print("\nNo rows available; leaving the generated corpus as is.")
        return

    # ---- Composition ------------------------------------------------------
    # The corpus is built in two steps. First each source is brought to its
    # share of the whole. Then every source is resampled to the severity
    # prior, so that no source can dominate a level and each level keeps a
    # contribution from each source.
    active = [name for name, rows in pools.items()
              if rows and SOURCE_SHARES.get(name, 0) > 0]
    total_share = sum(SOURCE_SHARES[name] for name in active)

    combined: list[dict] = []
    for source in active:
        rows = pools[source]
        share = SOURCE_SHARES[source] / total_share
        wanted = max(1, int(len(rows) * share))
        if len(rows) > wanted:
            rows = rng.sample(rows, wanted)
        rows = resample_to_prior(rows, rng=rng)
        combined.extend(rows)
        print(f"  {source:16} kept {len(rows):6,} rows")

    # ---- Deduplicate ------------------------------------------------------
    seen: set[str] = set()
    unique: list[dict] = []
    for row in combined:
        key = row["text"].strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(row)
    print(f"\n  after de-duplication: {len(unique):,} rows "
          f"({len(combined) - len(unique):,} duplicates removed)")

    # ---- Grouped split ----------------------------------------------------
    # Every row presenting the same symptom set lands in the same partition.
    for row in unique:
        bucket = _bucket(_group_key(row))
        row["split"] = ("train" if bucket < 8
                        else ("val" if bucket == 8 else "test"))

    rng.shuffle(unique)

    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES,
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(unique)

    # ---- Report -----------------------------------------------------------
    by_source = Counter(row["source"] for row in unique)
    by_level = Counter(str(row["triage_level"]) for row in unique)
    by_split = Counter(row["split"] for row in unique)
    by_language = Counter(row["language"] for row in unique)

    print(f"\nwrote {OUT.relative_to(ROOT)}: {len(unique):,} rows")
    print("\n  source          rows")
    for name, count in sorted(by_source.items()):
        print(f"  {name:14} {count:6,}")
    print("\n  split           rows")
    for name in ("train", "val", "test"):
        print(f"  {name:14} {by_split[name]:6,}")
    print("\n  language        rows")
    for name, count in by_language.most_common():
        print(f"  {name:14} {count:6,}")

    print("\n  level   corpus    share")
    for level in "12345":
        share = 100 * by_level[level] / len(unique)
        print(f"  {level}     {by_level[level]:6,}  {share:5.1f}%")

    # The split is only meaningful if it actually separates the groups.
    train_keys = {_group_key(row) for row in unique if row["split"] == "train"}
    test_keys = {_group_key(row) for row in unique if row["split"] == "test"}
    overlap = len(train_keys & test_keys)
    print(f"\n  symptom groups: train {len(train_keys):,}  test {len(test_keys):,}  "
          f"overlap {overlap}")

    metrics_path = (ROOT / "backend" / "app" / "ai" / "artifacts"
                    / "triage_corpus_report.json")
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps({
        "rows": len(unique),
        "by_source": dict(by_source),
        "by_split": dict(by_split),
        "by_language": dict(by_language),
        "by_level": {k: by_level[k] for k in sorted(by_level)},
        "level_share": {
            level: round(by_level[level] / len(unique), 4) for level in "12345"
        },
        "split_rule": "sha256 of the extracted symptom set",
        "train_test_group_overlap": overlap,
        "severity_prior": describe_prior(),
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n  report -> {metrics_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
