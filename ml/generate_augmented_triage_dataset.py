# -*- coding: utf-8 -*-
"""Generate the augmented multilingual triage corpus.

What this adds over the base corpus
-----------------------------------
The base corpus (``ml/generate_triage_dataset.py``) assembles notes from the
lexicon's surface forms. Every note is well formed and every symptom is
written the way the lexicon spells it. The result is a model that has never
seen a patient.

This generator produces the corpus the product actually meets:

* **Dialect and colloquial wording.** Bangladeshi patients do not write
  "জ্বর জ্বর ভাব"; they write "জ্বর লাগছে", "নাই", "হইলো", "ভাইয়া".
* **Code-switching.** Real notes mix English medical words into Bangla
  sentences and Bangla words into English sentences.
* **Speech-recognition noise.** The browser recogniser returns text with
  dropped words, mangled romanisation and inserted fillers.
* **Typing noise.** One-thumb typing transposes letters and drops characters.
* **Negated symptoms.** A patient who says "no fever" is describing a
  different presentation from one who says "fever". The base corpus barely
  contained a negation at all.
* **Every demographic band.** Infants, children, pregnancy and the elderly
  change what the same symptoms mean.
* **The real severity prior.** The base corpus was close to uniform across
  the five levels. No emergency department is uniform: over half of arrivals
  are level 3. The corpus is resampled towards the distribution the US CDC
  emergency survey actually records.

The rule that keeps this honest
-------------------------------
Every label is derived from **what the runtime extractor makes of the finished
text**, never from the symptoms that were intended. A variation that
accidentally changes the clinical meaning therefore produces a different
label, and the corpus stays consistent with what the model will see at
serving time.

Deterministic: seed 42.

Output: data/triage/triage_augmented_dataset.csv
"""
from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "ml"))

from app.ai.extraction import extract  # noqa: E402
from app.ai.lexicon import QUALIFIERS, SYMPTOMS  # noqa: E402
from app.ai.safety import check_red_flags  # noqa: E402

from severity_prior import target_prior  # noqa: E402
from severity_rules import severity_for  # noqa: E402
from synthetic_variation import pick_profile, vary_text  # noqa: E402

SEED = 42
OUT = ROOT / "data" / "triage" / "triage_augmented_dataset.csv"

# How many rows to generate. The base corpus contributes 30,000 clean rows;
# this corpus contributes the variation the base corpus lacks.
TARGET_ROWS = 34000

# Demographic bands and how often each appears. Bangladeshi primary care is
# not an adult population: children and infants are a large share of it, and
# the elderly are a smaller but clinically important one.
AGE_BANDS = [
    ("infant", 0, 1, 0.09),
    ("child", 2, 12, 0.17),
    ("adolescent", 13, 17, 0.09),
    ("adult", 18, 45, 0.34),
    ("middle", 46, 64, 0.20),
    ("elderly", 65, 90, 0.11),
]

# Symptom groups that co-occur clinically. Sampling from these instead of
# picking symptoms uniformly keeps the corpus medically plausible. The groups
# drive the *second* symptom of a presentation; the first is chosen from the
# band that matches the target severity.
CO_OCCURRENCE = [
    ["fever", "body_ache", "headache"],
    ["fever", "cough", "sore_throat"],
    ["cough", "shortness_of_breath", "chest_pain"],
    ["chest_pain", "shortness_of_breath", "palpitations"],
    ["chest_pain", "sweating", "dizziness"],
    ["diarrhea", "vomiting", "abdominal_pain"],
    ["headache", "dizziness", "blurred_vision"],
    ["runny_nose", "sore_throat", "cough"],
    ["joint_pain", "body_ache", "fever"],
    ["heartburn", "abdominal_pain", "vomiting"],
    ["frequent_urination", "excessive_thirst", "fatigue"],
    ["skin_rash", "itching", "fever"],
    ["back_pain", "joint_pain"],
    ["anxiety", "palpitations", "insomnia"],
    ["weight_loss", "fatigue", "night_sweats"],
    ["swelling", "shortness_of_breath", "fatigue"],
    ["burning_urination", "frequent_urination", "fever"],
    ["bleeding_gum", "fatigue", "pallor"],
    ["missed_period", "vomiting", "fatigue"],
    ["pregnancy_pain", "abdominal_pain", "dizziness"],
    ["constipation", "abdominal_pain", "bloated"],
    ["weight_loss", "cough", "night_sweats"],
    ["burn_injury", "severe_bleeding", "swelling"],
    ["dog_bite", "swelling", "wound"],
    ["accident_injury", "chest_pain", "unconscious"],
    ["ear_pain", "fever", "hearing_loss"],
    ["eye_pain", "blurred_vision", "itching"],
    ["toothache", "swelling", "fever"],
    ["jaundice", "fatigue", "abdominal_pain"],
    ["high_bp", "headache", "blurred_vision"],
]

# Presentations that must be labelled emergency. Kept explicit so the corpus
# always contains the red-flag combinations the safety layer screens for.
RED_FLAG_SETS = [
    ["chest_pain", "shortness_of_breath"],
    ["unconscious"],
    ["severe_bleeding"],
    ["high_fever", "stiff_neck"],
    ["facial_droop", "slurred_speech"],
    ["one_sided_numbness", "slurred_speech"],
    ["seizure"],
    ["blood_vomiting"],
    ["pregnancy_bleeding"],
    ["snake_bite"],
    ["chest_pain", "sweating"],
    ["shortness_of_breath"],
    ["sudden_severe_headache", "stiff_neck"],
]

# Clinical presentations the base lexicon covers through the public Bangla
# disease-association vocabulary. These are the symptoms a real Bangladeshi
# patient is most likely to describe, and several of them the base lexicon
# has no identifier for at all. Adding them widens the vocabulary the model
# can recognise rather than only re-phrasing what it already knows.
EXTRA_SYMPTOMS: dict[str, dict] = {
    "bleeding_gum": {
        "bn": ["দাঁতের গোড়া দিয়ে রক্ত পড়ছে", "রক্তিযোত্ত রক্তপাত"],
        "bl": ["daner gora diye rokto porche", "roktojott roktopat"],
        "en": ["gums are bleeding", "bleeding gums"],
        "specialty": "General Medicine", "level": 2,
    },
    "pallor": {
        "bn": ["মুখ ফ্যাকাশে", "শরীর ফ্যাকাশে", "চোখের ভেতর সাদা"],
        "bl": ["mukh fakase", "shorir fakase", "choker vitor sada"],
        "en": ["pale face", "look very pale", "pale skin"],
        "specialty": "General Medicine", "level": 2,
    },
    "bloated": {
        "bn": ["পেট ফোলা", "পেটে গ্যাস", "পেট ফুলে আছে"],
        "bl": ["pet fola", "pete gas", "pet fule ache"],
        "en": ["bloated stomach", "stomach feels swollen", "bloating"],
        "specialty": "Gastroenterology", "level": 1,
    },
    "hearing_loss": {
        "bn": ["কানে কম শুনছি", "কানে শব্দ কম", "শ্রবণ কমে গেছে"],
        "bl": ["kane kom shunchhi", "kane shobdo kom"],
        "en": ["hearing is reduced", "cannot hear properly", "hearing loss"],
        "specialty": "ENT", "level": 2,
    },
    "wound": {
        "bn": ["কাটা পড়েছে", "ঘা হয়েছে", "ক্ষত হয়েছে"],
        "bl": ["kata poreche", "gha hoyeche", "khot hoyeche"],
        "en": ["deep cut", "the wound is open", "bleeding wound"],
        "specialty": "Emergency Medicine", "level": 2,
    },
}


def _all_symptoms() -> dict[str, dict]:
    """The lexicon plus the extra presentations the base corpus lacked."""
    merged = dict(SYMPTOMS)
    merged.update(EXTRA_SYMPTOMS)
    return merged


SYMPTOM_TABLE = _all_symptoms()


def _severity_label(symptoms: list[str], age: int | None, qualifier: str | None,
                    duration_days: int | None) -> int:
    """Severity on our own scale, from the symptoms the extractor found.

    The rule itself lives in ``ml/severity_rules.py`` so that every corpus
    generator and the serving path share one implementation. Crucially it is
    applied to the *extracted* symptoms, not the intended ones, so a
    variation that changes the meaning changes the label with it.
    """
    return severity_for(
        symptoms,
        age,
        qualifier,
        duration_days,
        symptom_levels={name: entry["level"] for name, entry in SYMPTOM_TABLE.items()},
        red_flag_check=check_red_flags,
    )


def _sample_symptoms(rng: random.Random, target: int) -> list[str]:
    """Pick a symptom set that can plausibly present at the target severity.

    Each level has its own pool of symptoms whose lexicon acuity matches it.
    Mixing pools is what would push a row into the wrong band, so the pools
    are kept separate and the modifiers are chosen afterwards to land the
    derived severity exactly on the target.
    """
    if target == 5:
        group = list(rng.choice(RED_FLAG_SETS))
        if rng.random() < 0.3:
            extra = rng.choice(list(SYMPTOM_TABLE))
            if extra not in group:
                group.append(extra)
        return group

    pool = [name for name, entry in SYMPTOM_TABLE.items() if entry["level"] == target]
    if not pool:
        pool = list(SYMPTOM_TABLE)

    chosen = [rng.choice(pool)]

    # A second, quieter symptom makes the presentation more like a real one
    # without changing the band, as long as it cannot complete a red-flag
    # combination or push the count over the multi-symptom threshold.
    if target >= 2 and rng.random() < 0.55:
        quieter = [
            name for name, entry in SYMPTOM_TABLE.items()
            if entry["level"] < target and name not in chosen
        ]
        if quieter:
            chosen.append(rng.choice(quieter))

    return chosen


# Combinations that must never appear in a row that is not meant to be an
# emergency. The safety layer would fire on them and the row's label would
# contradict its intent.
_RED_FLAG_PARTNERS: dict[str, set[str]] = {
    "chest_pain": {"sweating", "shortness_of_breath"},
    "stiff_neck": {"fever", "high_fever", "headache", "sudden_severe_headache"},
    "sudden_severe_headache": {"stiff_neck"},
}


def _creates_red_flag(symptoms: list[str], age: int | None) -> bool:
    """Whether this symptom set would trip a safety rule."""
    members = set(symptoms)
    for name, partners in _RED_FLAG_PARTNERS.items():
        if name in members and members & partners:
            return True
    return bool(check_red_flags(symptoms, age))


def _fit_modifiers(rng: random.Random, symptoms: list[str], age: int | None,
                   target: int) -> tuple[str | None, int | None] | None:
    """Choose a qualifier and a duration that land the severity on target.

    The severity is derived from the symptoms plus three modifiers, and only
    two of them are free: the age band shifts the level up for infants and
    the elderly. Searching over the modifier combinations is cheaper and far
    more precise than throwing away rows until the right one appears.
    """
    qualifiers = [None, "severe", "mild", "intermittent"]
    durations: list[int | None] = [None, 0, 1, 2, 3, 5, 7, 10, 14, 21, 30, 60]

    # Preferred order: no qualifier first, then the common durations.
    for qualifier in qualifiers:
        for duration in durations:
            level = _severity_label(symptoms, age, qualifier, duration)
            if level == target:
                return qualifier, duration
    return None


def _age_for_target(rng: random.Random, target: int) -> tuple[int | None, str]:
    """Pick an age band.

    Infants and the elderly are escalated by one band, so the age has to be
    chosen together with the target severity, not after it.
    """
    # A child or an elderly patient shifts the band up, so those bands are
    # only used for the lower targets unless the symptom set is a red flag.
    elevated = target >= 4
    candidates = [
        (name, low, high, weight)
        for name, low, high, weight in AGE_BANDS
        if elevated or name not in ("infant", "elderly")
    ]
    if not candidates:
        candidates = list(AGE_BANDS)
    band = rng.choices(
        [name for name, _, _, _ in candidates],
        weights=[weight for _, _, _, weight in candidates],
        k=1,
    )[0]
    for name, low, high, _ in candidates:
        if name == band:
            return rng.randint(low, high), band
    return rng.randint(18, 45), "adult"


def _surface(rng: random.Random, symptom: str, lang: str) -> str:
    entry = SYMPTOM_TABLE[symptom]
    if lang == "mixed":
        lang = rng.choice(["bn", "bl", "en"])
    forms = entry.get(lang) or entry.get("en") or [symptom]
    return rng.choice(forms)


def _compose(rng: random.Random, symptoms: list[str], lang: str,
             qualifier: str | None, duration_text: str | None) -> str:
    """Assemble a note in the requested register."""
    parts = []
    for index, symptom in enumerate(symptoms):
        text = _surface(rng, symptom, lang)
        if qualifier and index == 0:
            qualifier_forms = QUALIFIERS[qualifier].get(lang) or QUALIFIERS[qualifier]["en"]
            text = f"{rng.choice(qualifier_forms)} {text}"
        parts.append(text)

    connector_lang = rng.choice(["bn", "bl", "en"]) if lang == "mixed" else lang
    connector = {
        "bn": rng.choice([", ", " এবং ", " আর ", ", সাথে ", " ও "]),
        "bl": rng.choice([", ", " ar ", " and ", ", sathe "]),
        "en": rng.choice([", ", " and ", ", also ", " with "]),
    }[connector_lang]
    body = connector.join(parts)

    if duration_text:
        body = (
            f"{duration_text} {body}"
            if rng.random() < 0.5
            else f"{body} {duration_text}"
        )
    return body


def _duration_text(rng: random.Random, days: int, lang: str) -> str:
    """A phrase for a duration, in the requested register.

    The wording varies with the length: a patient says "since this morning"
    rather than "for 0 days".
    """
    if lang == "mixed":
        lang = rng.choice(["bn", "bl", "en"])

    if days == 0:
        options = {
            "bn": ["আজ সকাল থেকে", "আজ থেকে", "আজকে"],
            "bl": ["aj shokal theke", "aj theke", "ajke"],
            "en": ["since this morning", "since today", "today"],
        }
    elif days == 1:
        options = {
            "bn": ["গতকাল থেকে", "গতকাল"],
            "bl": ["gotokal theke", "gotokal"],
            "en": ["since yesterday", "yesterday"],
        }
    elif days < 7:
        options = {
            "bn": [f"{days} দিন ধরে", f"{_bn_number(days)} দিন ধরে"],
            "bl": [f"{days} din dhore", f"{_bl_number(days)} din dhore"],
            "en": [f"for {days} days", f"for {_en_number(days)} days"],
        }
    elif days < 14:
        options = {
            "bn": ["এক সপ্তাহ ধরে", "সপ্তাহ ধরে"],
            "bl": ["ek shoptaho dhore", "shoptaho dhore"],
            "en": ["for a week", "for one week"],
        }
    elif days < 30:
        options = {
            "bn": [f"{days // 7} সপ্তাহ ধরে", "দুই সপ্তাহ ধরে"],
            "bl": [f"{days // 7} shoptaho dhore", "dui shoptaho dhore"],
            "en": [f"for {days // 7} weeks", "for two weeks"],
        }
    else:
        months = max(1, days // 30)
        options = {
            "bn": [f"{months} মাস ধরে", "এক মাস ধরে"],
            "bl": [f"{months} mash dhore", "ek mash dhore"],
            "en": [f"for {months} months", "for a month"],
        }
    return rng.choice(options[lang])


def _bn_number(value: int) -> str:
    words = {1: "এক", 2: "দুই", 3: "তিন", 4: "চার", 5: "পাঁচ", 6: "ছয়",
             7: "সাত", 8: "আট", 9: "নয়", 10: "দশ", 11: "এগারো", 12: "বারো"}
    return words.get(value, str(value))


def _bl_number(value: int) -> str:
    words = {1: "ek", 2: "dui", 3: "tin", 4: "char", 5: "pach", 6: "choy",
             7: "sat", 8: "at", 9: "noy", 10: "dosh", 11: "egaro", 12: "baro"}
    return words.get(value, str(value))


def _en_number(value: int) -> str:
    words = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six",
             7: "seven", 8: "eight", 9: "nine", 10: "ten", 11: "eleven",
             12: "twelve"}
    return words.get(value, str(value))


def _target_levels(rng: random.Random, count: int) -> list[int]:
    """Draw the severity level each row should end up with.

    The prior comes from ``ml/severity_prior.py``, which holds the record of
    how the emergency-department survey's inverted scale maps onto ours and
    why both ends are lifted above it.
    """
    prior = target_prior()
    levels = sorted(prior)
    weights = [prior[level] for level in levels]
    return [
        int(rng.choices(levels, weights=weights, k=1)[0])
        for _ in range(count)
    ]


def _write_row(writer, row: dict) -> None:
    writer.writerow(row)


def main() -> None:
    rng = random.Random(SEED)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    # The severity each row should end up with is drawn first, then a
    # presentation is built to match it. A row is kept only when the severity
    # the extractor derives from the *finished* text equals the target, which
    # is what keeps the corpus's severity distribution honest.
    targets = _target_levels(rng, TARGET_ROWS * 4)

    rows: list[dict] = []
    seen: set[str] = set()
    attempts = 0
    target_index = 0

    while len(rows) < TARGET_ROWS and attempts < TARGET_ROWS * 40:
        attempts += 1
        if target_index >= len(targets):
            target_index = 0

        target_level = targets[target_index]
        target_index += 1

        age, age_band = _age_for_target(rng, target_level)
        symptoms = _sample_symptoms(rng, target_level)
        if not symptoms:
            continue

        # A non-emergency row must not accidentally contain a red-flag
        # combination, and an emergency row must contain one.
        if target_level == 5:
            if not _creates_red_flag(symptoms, age):
                continue
        else:
            if _creates_red_flag(symptoms, age):
                continue

        fitted = _fit_modifiers(rng, symptoms, age, target_level)
        if fitted is None:
            continue
        qualifier, duration_days = fitted

        language = rng.choices(
            ["bn", "bl", "en", "mixed"], weights=[0.42, 0.26, 0.12, 0.20], k=1
        )[0]
        channel = rng.choices(["typed", "voice"], weights=[0.62, 0.38], k=1)[0]

        duration_text = None
        if duration_days is not None:
            duration_text = _duration_text(rng, duration_days, language)

        text = _compose(rng, symptoms, language, qualifier, duration_text)

        # ---- Variation ----------------------------------------------------
        profile = pick_profile(channel, rng)
        text, applied = vary_text(text, rng, profile)

        # A note may also deny a symptom it also mentions. That is how
        # patients actually speak, and it is the case the base corpus
        # almost never held.
        if rng.random() < 0.14 and symptoms:
            from synthetic_variation import negate_symptom

            victim = rng.choice(symptoms)
            surface = _surface(rng, victim, language)
            result = negate_symptom(text, surface, rng)
            if result:
                text = result
                applied.append("negated")

        # ---- Label from what the runtime will see -------------------------
        extracted = extract(text)
        if not extracted.symptoms:
            # A note whose symptoms the extractor cannot find is useless as
            # training data: the model would be learning from a label the
            # runtime can never reproduce.
            continue

        qualifier_for_label = qualifier if qualifier in ("severe", "mild") else None
        level = _severity_label(
            extracted.symptoms,
            age if age is not None else extracted.age,
            qualifier_for_label,
            duration_days if duration_days is not None else extracted.duration_days,
        )

        if level != target_level:
            continue

        key = text.lower()
        if key in seen:
            continue
        seen.add(key)

        rows.append(
            {
                "text": text,
                "language": language,
                "input_channel": channel,
                "register": profile.name,
                "variations": "|".join(sorted(set(applied))),
                "symptoms": "|".join(extracted.symptoms),
                "negated_symptoms": "|".join(extracted.negated_symptoms),
                "duration_days": "" if duration_days is None else duration_days,
                "qualifier": qualifier or "",
                "age": "" if age is None else age,
                "age_band": age_band,
                "triage_level": level,
            }
        )

    fieldnames = [
        "text", "language", "input_channel", "register", "variations",
        "symptoms", "negated_symptoms", "duration_days", "qualifier",
        "age", "age_band", "triage_level",
    ]
    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            _write_row(writer, row)

    # ---- Report ----------------------------------------------------------
    from collections import Counter

    levels = Counter(row["triage_level"] for row in rows)
    languages = Counter(row["language"] for row in rows)
    registers = Counter(row["register"] for row in rows)
    channels = Counter(row["input_channel"] for row in rows)
    bands = Counter(row["age_band"] for row in rows)
    negated = sum(1 for row in rows if row["negated_symptoms"])

    print(f"rows={len(rows):,} -> {OUT}")
    print("  level   :", {k: levels[k] for k in sorted(levels)})
    print("  language:", dict(languages.most_common()))
    print("  register:", dict(registers.most_common()))
    print("  channel :", dict(channels))
    print("  age band:", dict(bands))
    print(f"  notes carrying a negated symptom: {negated:,}")

    distinct = len({row["text"] for row in rows})
    vocab = set()
    for row in rows:
        vocab.update(row["text"].lower().split())
    print(f"  distinct texts: {distinct:,}   distinct tokens: {len(vocab):,}")


if __name__ == "__main__":
    main()
