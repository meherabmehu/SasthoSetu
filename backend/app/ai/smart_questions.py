# -*- coding: utf-8 -*-
"""Choosing the few questions that matter for this patient.

After the danger checks, two kinds of question remain:

* urgency checks: a question whose answer would complete an urgency rule for
  what is already known (side pain once burning urine and fever are known,
  how long for a cough, what a chest pain feels like). These raise urgency even when they barely change
  the likely cause, so they are not left to chance.
* smart questions: the question that best separates this patient's likely
  causes, chosen by expected information gain over their chances. The chances
  already use the symptoms, age, temperature, duration and every answer, so
  the questions change whenever any of those change.

Seriousness changes how hard it looks. While a serious illness (dengue,
typhoid, appendicitis, anything the knowledge base marks as a red flag) is
still in doubt, the chooser also values questions that confirm or rule it
out, the interview does not stop on a milder leader, and it may ask up to
MAX_SERIOUS_QUESTIONS. A mild presentation stops after MAX_SMART_QUESTIONS
at most, and as soon as one cause is clearly ahead.

Questions from the doctor's checklist for the patient's own complaints
(``related``) are preferred to equally useful questions about something the
patient never mentioned.
"""
from __future__ import annotations

import math
from typing import Optional

from .conditions import CONDITIONS
from .differential import answer_likelihoods, answer_options, symptom_yes
from .history_taking import REGISTRY, SAFETY_PRIORITY, applies_to_patient

MAX_SMART_QUESTIONS = 5
# While a serious illness is in doubt the interview may ask a few more.
MAX_SERIOUS_QUESTIONS = 8
STOP_CHANCE = 0.60
STOP_RATIO = 2.0
MIN_GAIN_BITS = 0.05
TOP_CANDIDATES = 6
# A serious illness with at least this chance is not left unresolved: the
# interview does not stop on a milder leader while it is open.
SERIOUS_DOUBT = 0.15
# Once the answers point to a serious illness (it leads, or reaches this
# chance, and the answers raised it by RISE over the note alone), the
# interview may ask up to MAX_SERIOUS_QUESTIONS to be sure. A fever that
# only starts with dengue ahead because of the season does not qualify.
SERIOUS_SUSPECT = 0.35
RISE = 1.25
# An emergency-type cause (cholera, appendicitis, pneumonia...) that is one of
# the top two at this chance or more is not left unresolved by the cap.
EMERGENCY_DOUBT = 0.25
# How much settling "serious or not" counts next to telling causes apart.
SERIOUS_WEIGHT = 1.0
# A question about the patient's own complaint wins a near tie.
RELATED_BONUS = 1.25

# Days answered to "how long", in buckets a patient would recognise.
_DURATION_BUCKETS = (1, 4, 10, 21, 90)

_FEVER = {"fever", "high_fever"}
_URINARY = {"burning_urination", "frequent_urination"}
_EYE = {"eye_pain", "blurred_vision"}
_RASH = {"rash", "skin_rash"}
# Every question ``urgency_question`` can ask. These are never cut by the cap.
URGENCY_CHECK_IDS = frozenset({
    "age", "sex", "pregnant", "duration", "severity",
    "symptom:burning_urination", "symptom:fever", "hx:urine:flank",
    "hx:cough:sputum", "hx:chest:character", "hx:throat:saliva", "hx:eye:injury",
    "hx:skin:mucosa", "hx:dizzy:fainted", "hx:fatigue:blood_loss",
})
# A level below a doctor's visit can still be raised by "severe".
_GP_VISIT = 3


def _entropy(chances: list[float]) -> float:
    return -sum(p * math.log2(p) for p in chances if p > 0)


def settled(chances: list[dict]) -> bool:
    """One cause is clearly ahead of the rest."""
    if not chances:
        return True
    top = chances[0]["chance"]
    second = chances[1]["chance"] if len(chances) > 1 else 0.0
    return top >= STOP_CHANCE and top >= STOP_RATIO * second


def is_serious(condition: str) -> bool:
    """A condition that needs a doctor soon, or is an emergency."""
    entry = CONDITIONS.get(condition, {})
    return bool(entry.get("red_flag") or entry.get("serious"))


def _confirmed_serious(chances: list[dict]) -> bool:
    return bool(chances) and settled(chances) and is_serious(chances[0]["condition"])


def serious_in_doubt(chances: list[dict]) -> bool:
    """A serious illness is possible but neither confirmed nor ruled out."""
    if _confirmed_serious(chances):
        return False
    return any(is_serious(item["condition"]) and item["chance"] >= SERIOUS_DOUBT
               for item in chances[:TOP_CANDIDATES])


def serious_suspected(chances: list[dict], before: list[dict] | None = None) -> bool:
    """The answers point to a serious illness that is not yet confirmed.

    ``before`` are the chances from the note alone; when given, the serious
    illness must also have risen since, so only the answers can extend the
    interview.
    """
    if not chances or _confirmed_serious(chances):
        return False
    earlier = {item["condition"]: item["chance"] for item in before or []}

    def rose(item: dict) -> bool:
        return before is None or item["chance"] >= RISE * earlier.get(item["condition"], 0.0)

    for rank, item in enumerate(chances[:TOP_CANDIDATES]):
        threshold = SERIOUS_DOUBT if rank == 0 else SERIOUS_SUSPECT
        if is_serious(item["condition"]) and item["chance"] >= threshold and rose(item):
            return True
    return False


def emergency_in_doubt(chances: list[dict]) -> bool:
    """An emergency-type cause is a close contender but not settled.

    Cholera at 28% behind gastroenteritis was left there by the five-question
    cap; a doctor would ask how often and how much before stopping.
    """
    if not chances or (settled(chances) and CONDITIONS.get(chances[0]["condition"], {}).get("red_flag")):
        return False
    return any(
        CONDITIONS.get(item["condition"], {}).get("red_flag") and item["chance"] >= EMERGENCY_DOUBT
        for item in chances[:2]
    )


def done(chances: list[dict]) -> bool:
    """Nothing more to find out: one cause leads and no serious one is open."""
    return settled(chances) and not serious_in_doubt(chances)


def _duration_fit(condition: str, days: int) -> float:
    span = CONDITIONS[condition].get("duration")
    if not span:
        return 1.0
    return 1.5 if span[0] <= days <= span[1] else 0.4


def _answer_model(question_id: str, conditions: list[str]) -> dict[str, tuple[list[float], list[float]]]:
    """For each answer: P(answer | condition), and the factor the scoring applies.

    The chances after an answer are the chances before times the factor the
    scoring uses, so the chooser expects exactly what will happen. How likely
    each answer is comes from the same numbers, normalised per condition.
    """
    if question_id.startswith("symptom:"):
        symptom = question_id.removeprefix("symptom:")
        yes = [symptom_yes(CONDITIONS[c], symptom) for c in conditions]
        no = [1 - p for p in yes]
        return {"yes": (yes, yes), "no": (no, no)}
    if question_id == "duration":
        weights = {str(days): [_duration_fit(c, days) for c in conditions] for days in _DURATION_BUCKETS}
        totals = [sum(column) for column in zip(*weights.values(), strict=True)]
        return {
            answer: ([w / t for w, t in zip(column, totals, strict=True)], column)
            for answer, column in weights.items()
        }
    tables = [answer_likelihoods(CONDITIONS[c].get("answers", {}).get(question_id, {}), question_id)
              for c in conditions]
    return {
        option: ([table[option] for table in tables], [table[option] for table in tables])
        for option in answer_options(question_id)
    }


def _prior(chances: list[dict]) -> tuple[list[str], list[float]]:
    top = chances[:TOP_CANDIDATES]
    total = sum(item["chance"] for item in top)
    return [item["condition"] for item in top], [item["chance"] / total for item in top]


def _posterior(prior: list[float], factors: list[float]) -> list[float]:
    joint = [p * f for p, f in zip(prior, factors, strict=True)]
    total = sum(joint)
    return [j / total for j in joint] if total else prior


def expected_chances(question_id: str, chances: list[dict]) -> dict[str, dict[str, float]]:
    """The top candidates' chances after each answer, as the scoring will set them."""
    conditions, prior = _prior(chances)
    return {
        answer: dict(zip(conditions, _posterior(prior, factors), strict=True))
        for answer, (_, factors) in _answer_model(question_id, conditions).items()
    }


def information_gain(question_id: str, chances: list[dict]) -> float:
    """Expected drop in uncertainty, in bits, over the top candidates."""
    conditions, prior = _prior(chances)
    expected = 0.0
    for likelihood, factors in _answer_model(question_id, conditions).values():
        answer = sum(p * q for p, q in zip(prior, likelihood, strict=True))
        if answer > 0:
            expected += answer * _entropy(_posterior(prior, factors))
    return _entropy(prior) - expected


def serious_gain(question_id: str, chances: list[dict]) -> float:
    """Expected drop in uncertainty, in bits, about whether the cause is serious."""
    conditions, prior = _prior(chances)
    serious = [is_serious(condition) for condition in conditions]
    if all(serious) or not any(serious):
        return 0.0

    def uncertainty(dist: list[float]) -> float:
        mass = sum(p for p, flag in zip(dist, serious, strict=True) if flag)
        return _entropy([mass, 1 - mass])

    expected = 0.0
    for likelihood, factors in _answer_model(question_id, conditions).values():
        answer = sum(p * q for p, q in zip(prior, likelihood, strict=True))
        if answer > 0:
            expected += answer * uncertainty(_posterior(prior, factors))
    return max(0.0, uncertainty(prior) - expected)


def _candidates(chances: list[dict], known: set[str], answers: dict, duration_known: bool,
                sex: str | None = None, age: int | None = None) -> set[str]:
    pool: set[str] = set()
    for item in chances[:TOP_CANDIDATES]:
        entry = CONDITIONS[item["condition"]]
        pool.update(f"symptom:{name}" for name in entry["supporting"] if name not in known)
        pool.update(
            key for key in entry.get("answers", {})
            if key in REGISTRY and REGISTRY[key].priority < SAFETY_PRIORITY and key not in {"age"}
        )
        if entry.get("duration") and not duration_known:
            pool.add("duration")
    return {key for key in pool if key not in answers and applies_to_patient(key, sex, age)}


def smart_question(
    chances: list[dict], *, known: set[str], answers: dict, duration_known: bool,
    sex: str | None = None, age: int | None = None, related: frozenset[str] | set[str] = frozenset(),
) -> tuple[Optional[str], float]:
    """The most useful question still worth asking, and its value in bits."""
    if done(chances) or len(chances) < 2:
        return None, 0.0
    careful = serious_in_doubt(chances)
    scored = []
    for key in _candidates(chances, known, answers, duration_known, sex, age):
        value = information_gain(key, chances)
        if careful:
            value += SERIOUS_WEIGHT * serious_gain(key, chances)
        rank = value * (RELATED_BONUS if key in related else 1.0)
        scored.append((rank, value, key))
    useful = sorted((item for item in scored if item[1] >= MIN_GAIN_BITS), key=lambda item: (-item[0], item[2]))
    if not useful:
        return None, max((item[1] for item in scored), default=0.0)
    return useful[0][2], useful[0][1]


def urgency_question(
    symptoms: set[str], negated: set[str], answers: dict, *,
    basics: list[str], duration_known: bool, level: int, presenting: set[str] | None = None,
    fever_measured: bool = False,
) -> Optional[str]:
    """A question whose answer could complete an urgency rule, in clinical order.

    ``basics`` are the age, sex and pregnancy questions the history rules
    still want for this presentation (pregnancy decides several danger rules).
    ``presenting`` is what the patient came with: an eye injury is asked about
    for an eye complaint, not for an eye pain agreed to during a fever.
    """
    presenting = symptoms if presenting is None else presenting
    checks = list(basics)
    fever_known = bool(symptoms & _FEVER)
    if symptoms & (_URINARY | {"blood_in_urine"}):
        # The kidney infection rule needs burning or frequency, fever and side pain.
        if not symptoms & _URINARY:
            if "burning_urination" not in negated:
                checks.append("symptom:burning_urination")
        elif fever_known:
            checks.append("hx:urine:flank")
        elif not negated & _FEVER and not fever_measured:
            # A thermometer reading already decided it.
            checks.append("symptom:fever")
    if "chest_pain" in symptoms:
        # Pressing pain points to the heart, sharp pain to the lungs.
        checks.append("hx:chest:character")
    if "cough" in symptoms:
        if not duration_known and not symptoms & {"weight_loss", "night_sweats"}:
            checks.append("duration")
        checks.append("hx:cough:sputum")
    if "sore_throat" in symptoms:
        checks.append("hx:throat:saliva")
    if presenting & _EYE:
        checks.append("hx:eye:injury")
    if symptoms & (_RASH | {"itching"}):
        # Sores in the mouth or eyes with a skin complaint can be a drug reaction.
        checks.append("hx:skin:mucosa")
    if "dizziness" in symptoms:
        checks.append("hx:dizzy:fainted")
    if symptoms & {"fatigue", "weakness"}:
        checks.append("hx:fatigue:blood_loss")
    if level < _GP_VISIT:
        checks.append("severity")
    return next((key for key in checks if key not in answers), None)
