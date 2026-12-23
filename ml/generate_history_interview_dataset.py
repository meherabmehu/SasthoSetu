"""Generate synthetic doctor-style interview cases. Writes no patient data.

Every case is a short complaint note for one history template, in one
language (Bangla, Banglish, English or a Bangla-English mix), for one age
band and sex, with one answer profile:

- ``benign``: no to every yes/no, the mildest choice, "mild" and "getting better";
- ``worsening``: the same, but "severe" and "getting worse";
- ``getting_worse``: "moderate" but "getting worse", so the course question
  alone decides the doctor's-visit floor;
- ``red_flag``: the answers that raise that template's emergency flag or
  urgency floor (only for templates that have one).

Each case lists the history elements a doctor would expect to be asked (age,
sex when it matters, and the template's three essential points), the lowest
acceptable urgency and whether it must end as an emergency. The expected
values come from the reviewed rules in ``history_taking`` and ``safety``, not
from running the interview. ``evaluate_history_interview.py`` runs the cases
through the real engine.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.ai.history_taking import REGISTRY, TEMPLATES, history_flags  # noqa: E402
from app.ai.lexicon import SYMPTOMS  # noqa: E402
from app.ai.safety import check_red_flags  # noqa: E402

SEED = 20261223
OUTPUT = ROOT / "data" / "triage" / "history_interview_cases.csv.gz"
LANGUAGES = ("bn", "bl", "en", "mixed")
AGE_BANDS = {"child": (6, 11), "adult": (20, 45), "older": (60, 80)}
SEXES = ("female", "male")
COLUMNS = (
    "case_id", "complaint", "language", "note", "age_band", "age", "sex", "profile",
    "answers_json", "expected_elements", "expected_min_level", "expect_emergency", "expected_finding",
)
BANGLA_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

# The answers that raise each template's own flag or floor (history_taking:
# history_flags and history_floor), the level they must reach, and the note
# symptom the rule needs, if the template has several triggers.
RED_FLAGS = {
    "headache": ({"symptom:stiff_neck": "yes"}, "EMERGENCY", None),
    "chest_pain": ({"hx:chest:character": "pressure", "hx:chest:radiation": "yes"}, "EMERGENCY", None),
    "abdominal_pain": ({"pregnant": "yes"}, "EMERGENCY", None),
    "cough": ({"hx:cough:sputum": "blood"}, "GP_VISIT", None),
    "urinary": ({"symptom:burning_urination": "yes", "symptom:fever": "yes", "hx:urine:flank": "yes"}, "GP_VISIT", None),
    "musculoskeletal": ({"hx:msk:numbness": "yes"}, "EMERGENCY", None),
    "skin": ({"hx:skin:mucosa": "yes"}, "SPECIALIST", None),
    "dizziness": ({"symptom:one_sided_numbness": "yes"}, "EMERGENCY", None),
    "sore_throat": ({"hx:throat:saliva": "yes"}, "GP_VISIT", None),
    "eye": ({"hx:eye:sudden_loss": "yes"}, "EMERGENCY", None),
    "pregnancy": ({"hx:preg:movement": "yes"}, "EMERGENCY", None),
    "fever": ({"dengue_warning_abdomen": "yes"}, "EMERGENCY", "high_fever"),
}
# The mildest answer to each choice question, where the first option is not it.
BENIGN_CHOICE = {"hx:chest:character": "burning", "hx:fever:measured": "below_100", "severity": "mild", "course": "better"}
# The urgency floor (history_floor code) a profile must produce. Emergencies
# are checked by level instead.
FLOOR_FINDING = {
    "cough": "coughing_blood", "urinary": "kidney_infection_signs",
    "skin": "skin_mucosa", "sore_throat": "cannot_swallow_saliva",
}
# A red-flag profile only makes sense for some patients.
RED_FLAG_APPLIES = {
    "abdominal_pain": lambda band, sex: sex == "female" and band == "adult",
}
DURATION = {"bn": "২ দিন", "bl": "2 din", "en": "2 days", "mixed": "২ days"}


def _note(trigger: str, language: str, rng: random.Random) -> str:
    # A short sentence, the way a patient starts: "আমার জ্বর", "amar jor".
    forms = SYMPTOMS[trigger]
    if language == "mixed":
        return f"আমার {rng.choice(forms['bn'])}, {rng.choice(forms['en'])}"
    return {"bn": "আমার {}", "bl": "amar {}", "en": "I have {}"}[language].format(rng.choice(forms[language]))


def _is_emergency_note(trigger: str) -> bool:
    """A complaint that is a danger sign by itself ends the interview at once."""
    return bool(check_red_flags([trigger]) or history_flags({trigger}, {}))


def _number(value: int, language: str, unit: str = "") -> str:
    text = str(value).translate(BANGLA_DIGITS) if language == "bn" else str(value)
    return f"{text} {unit}".strip()


def _profile_answers(template, profile: str, age: int, sex: str, language: str,
                     red_flag: dict[str, str] | None = None) -> dict[str, str]:
    answers: dict[str, str] = {}
    for key, question in REGISTRY.items():
        if question.kind == "number":
            continue
        if question.kind == "free_text":
            answers[key] = "না" if language == "bn" else "none"
            continue
        values = [option["value"] for option in question.options]
        answers[key] = BENIGN_CHOICE.get(key) or ("no" if "no" in values else values[0])
    answers["sex"] = sex
    answers["age"] = _number(age, language, {"bn": "বছর", "bl": "bochor"}.get(language, ""))
    answers["duration"] = DURATION[language]
    answers["hx:preg:months"] = _number(4, language)
    if profile == "worsening":
        answers["severity"] = "severe"
        answers["course"] = "worse"
    if profile == "getting_worse":
        answers["severity"] = "moderate"
        answers["course"] = "worse"
    if profile == "red_flag":
        answers.update(red_flag if red_flag is not None else RED_FLAGS[template.complaint][0])
    return answers


def _expected_elements(template, note_symptoms: set[str], band: str) -> list[str]:
    elements = ["age"]
    # Sex only decides the pregnancy question, so it is expected only where
    # pregnancy is possible (the adult band is 20-45).
    if template.sex_relevant and band == "adult":
        elements.append("sex")
    for key in template.essential:
        if key.startswith("symptom:") and key.removeprefix("symptom:") in note_symptoms:
            continue
        elements.append(key)
    return elements


WORSE = {"worsening", "getting_worse"}


def build_cases() -> list[dict]:
    rng = random.Random(SEED)
    cases = []
    for complaint, template in TEMPLATES.items():
        triggers = sorted(template.triggers)
        for language in LANGUAGES:
            for band, (low, high) in AGE_BANDS.items():
                for sex in SEXES:
                    if complaint == "pregnancy" and (sex != "female" or band != "adult"):
                        continue
                    profiles = ["benign", "worsening", "getting_worse"]
                    applies = RED_FLAG_APPLIES.get(complaint, lambda _band, _sex: True)
                    if complaint in RED_FLAGS and applies(band, sex):
                        profiles.append("red_flag")
                    for profile in profiles:
                        trigger = triggers[len(cases) % len(triggers)]
                        extra = RED_FLAGS.get(complaint, (None, None, None))[2] if profile == "red_flag" else None
                        if extra:
                            trigger = extra if extra in template.triggers else trigger
                        if complaint == "pregnancy" and _is_emergency_note(trigger) and profile != "red_flag":
                            trigger = "missed_period"
                        age = rng.randint(low, high)
                        note = _note(trigger, language, rng)
                        note_symptoms = {trigger}
                        bypass = _is_emergency_note(trigger)
                        rule = RED_FLAGS.get(complaint)
                        emergency = bypass or (profile == "red_flag" and rule[1] == "EMERGENCY")
                        if bypass:
                            min_level = "EMERGENCY"
                        elif profile == "red_flag":
                            min_level = rule[1]
                        elif profile in WORSE:
                            min_level = "GP_VISIT"
                        else:
                            min_level = "SELF_CARE"
                        answers = _profile_answers(template, profile, age, sex, language)
                        if bypass:
                            finding = ""
                        elif profile in WORSE:
                            finding = "severe_or_worsening"
                        elif profile == "red_flag":
                            finding = FLOOR_FINDING.get(complaint, "")
                        else:
                            finding = ""
                        cases.append({
                            "case_id": f"hx-{len(cases) + 1:04d}",
                            "complaint": complaint,
                            "language": language,
                            "note": note,
                            "age_band": band,
                            "age": age,
                            "sex": sex,
                            "profile": profile,
                            "answers_json": json.dumps(answers, ensure_ascii=False, sort_keys=True),
                            "expected_elements": "" if bypass else "|".join(
                                _expected_elements(template, note_symptoms, band)
                            ),
                            "expected_min_level": min_level,
                            "expect_emergency": int(emergency),
                            "expected_finding": finding,
                        })
    cases.extend(_merged_cases(rng, len(cases)))
    return cases


# Two complaints in one note. The templates merge, so these cases check that
# the question completing a danger combination is still asked and that
# severity and course still fit inside the cap.
MERGED = {
    "fever+headache": (("fever", "headache"), {"symptom:stiff_neck": "yes"}, "EMERGENCY", ""),
    "fever+cough": (("fever", "cough"), {"hx:cough:sputum": "blood"}, "GP_VISIT", "coughing_blood"),
    "chest_pain+fever": (("chest_pain", "fever"), {"symptom:sweating": "yes"}, "EMERGENCY", ""),
    "abdominal_pain+vomiting": (("abdominal_pain", "vomiting"), {"pregnant": "yes"}, "EMERGENCY", ""),
    "headache+dizziness": (("headache", "dizziness"), {"symptom:one_sided_numbness": "yes"}, "EMERGENCY", ""),
}
JOINERS = {"bn": "আমার {} আর {}", "bl": "amar {} ar {}", "en": "I have {} and {}"}


def _merged_cases(rng: random.Random, offset: int) -> list[dict]:
    cases = []
    for complaint, (pair, red_flag, red_level, red_finding) in MERGED.items():
        first, second = pair
        template = next(t for t in TEMPLATES.values() if first in t.triggers)
        for language in LANGUAGES:
            for band, (low, high) in AGE_BANDS.items():
                for sex in SEXES:
                    profiles = ["benign", "worsening", "getting_worse"]
                    if complaint != "abdominal_pain+vomiting" or (sex == "female" and band == "adult"):
                        profiles.append("red_flag")
                    for profile in profiles:
                        age = rng.randint(low, high)
                        if language == "mixed":
                            note = f"আমার {rng.choice(SYMPTOMS[first]['bn'])}, {rng.choice(SYMPTOMS[second]['en'])}"
                        else:
                            note = JOINERS[language].format(
                                rng.choice(SYMPTOMS[first][language]), rng.choice(SYMPTOMS[second][language]))
                        bypass = bool(check_red_flags([first, second]) or history_flags({first, second}, {}))
                        emergency = bypass or (profile == "red_flag" and red_level == "EMERGENCY")
                        min_level = ("EMERGENCY" if bypass else red_level if profile == "red_flag"
                                     else "GP_VISIT" if profile in WORSE else "SELF_CARE")
                        finding = "" if bypass else (
                            "severe_or_worsening" if profile in WORSE
                            else red_finding if profile == "red_flag" else "")
                        cases.append({
                            "case_id": f"hx-{offset + len(cases) + 1:04d}",
                            "complaint": complaint,
                            "language": language,
                            "note": note,
                            "age_band": band,
                            "age": age,
                            "sex": sex,
                            "profile": profile,
                            "answers_json": json.dumps(
                                _profile_answers(template, profile, age, sex, language, red_flag),
                                ensure_ascii=False, sort_keys=True),
                            # Essential points are scored on single complaints.
                            "expected_elements": "",
                            "expected_min_level": min_level,
                            "expect_emergency": int(emergency),
                            "expected_finding": finding,
                        })
    return cases


def write(cases: list[dict], path: Path = OUTPUT) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(cases)
    # A fixed gzip timestamp keeps the file byte-identical between runs.
    with path.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as stream:
        stream.write(buffer.getvalue().encode("utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    built = build_cases()
    write(built, args.output)
    print(f"Wrote {len(built)} synthetic interview cases to {args.output}")
