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

The interview stops once one cause is clearly ahead, when no question would
tell the causes apart, or after MAX_SMART_QUESTIONS.
"""
from __future__ import annotations

import math
from typing import Optional

from .conditions import CONDITIONS
from .differential import answer_likelihoods, answer_options, symptom_yes
from .history_taking import REGISTRY, SAFETY_PRIORITY

MAX_SMART_QUESTIONS = 5
STOP_CHANCE = 0.60
STOP_RATIO = 2.0
MIN_GAIN_BITS = 0.05
TOP_CANDIDATES = 6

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


def _candidates(chances: list[dict], known: set[str], answers: dict, duration_known: bool) -> set[str]:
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
    return {key for key in pool if key not in answers}


def smart_question(
    chances: list[dict], *, known: set[str], answers: dict, duration_known: bool,
) -> tuple[Optional[str], float]:
    """The most informative question still worth asking, and its gain."""
    if settled(chances) or len(chances) < 2:
        return None, 0.0
    scored = sorted(
        ((information_gain(key, chances), key) for key in _candidates(chances, known, answers, duration_known)),
        key=lambda pair: (-pair[0], pair[1]),
    )
    if not scored or scored[0][0] < MIN_GAIN_BITS:
        return None, scored[0][0] if scored else 0.0
    return scored[0][1], scored[0][0]


def urgency_question(
    symptoms: set[str], negated: set[str], answers: dict, *,
    basics: list[str], duration_known: bool, level: int,
) -> Optional[str]:
    """A question whose answer could complete an urgency rule, in clinical order.

    ``basics`` are the age, sex and pregnancy questions the history rules
    still want for this presentation (pregnancy decides several danger rules).
    """
    checks = list(basics)
    fever_known = bool(symptoms & _FEVER)
    if symptoms & (_URINARY | {"blood_in_urine"}):
        # The kidney infection rule needs burning or frequency, fever and side pain.
        if not symptoms & _URINARY:
            if "burning_urination" not in negated:
                checks.append("symptom:burning_urination")
        elif fever_known:
            checks.append("hx:urine:flank")
        elif not negated & _FEVER:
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
    if symptoms & _EYE:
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
