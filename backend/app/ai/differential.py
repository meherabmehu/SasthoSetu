# -*- coding: utf-8 -*-
"""Differential reasoning: ranking likely conditions from extracted symptoms.

This is deliberately a transparent scoring model rather than a learned one.
A patient — and more importantly a reviewing clinician — can be shown exactly
which symptoms drove each suggestion, which is not possible with an opaque
classifier and matters more here than a marginal accuracy gain.

Scoring, per condition:

    score = Σ(weight of each matched supporting symptom)
          × coverage factor      how much of the condition's picture is present
          × prior                baseline plausibility in Bangladesh
          × seasonal multiplier  dengue in monsoon, flu in winter
          × duration factor      TB needs a cough lasting weeks, not days
          − excluding penalty    symptoms that argue against it

Scores are then normalised across the surviving candidates so the output reads
as relative likelihood. It is never presented as a diagnosis, and the wording
in every response says so.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Optional

from .conditions import CONDITIONS, SEASONAL_PRIOR
from .lexicon_symptoms import SYMPTOMS
from .ranking import rank_conditions

# Below this share of the top score a candidate is dropped, unless it is a
# red-flag condition.
RELATIVE_CUTOFF = 0.25

# A red-flag condition is always shown once it has any real support, because
# the cost of omitting it is not symmetric with the cost of listing it.
RED_FLAG_MIN_SCORE = 1.5

# A serious condition is only raised on the strength of one everyday symptom.
# "Abdominal pain" alone fits appendicitis, an ulcer, typhoid and ordinary
# indigestion equally well, so naming the surgical one frightens people for no
# diagnostic gain. A single *alarming* symptom is different: chest pain on its
# own is worth raising a cardiac possibility for, because the symptom itself
# already carries the warning. The lexicon's severity level is what separates
# the two cases.
RED_FLAG_MIN_FEATURES = 2
ALARMING_SYMPTOM_LEVEL = 4

# One ordinary symptom does not identify a disease. Abdominal pain on its own
# is far more often indigestion than an ulcer, and back pain is far more often
# a strain than anything named. Below this many matched features the result is
# reported as a general explanation rather than as candidate diagnoses, so the
# interface does not print "52% peptic ulcer" on evidence that cannot support
# it. This applies to every condition, not to a hand-picked list.
NAMED_CONDITION_MIN_FEATURES = 2


def _is_alarming(name: str) -> bool:
    return SYMPTOMS.get(name, {}).get("level", 0) >= ALARMING_SYMPTOM_LEVEL


def is_underdetermined(symptoms: list[str] | set) -> bool:
    """True when the evidence is too thin to name specific conditions.

    A single everyday complaint is the common case in primary care and the
    honest answer is that it could be any of several ordinary things. An
    alarming symptom is treated differently: chest pain alone still earns a
    named cardiac possibility, because the symptom itself carries the warning.
    """

    names = set(symptoms)
    if len(names) >= NAMED_CONDITION_MIN_FEATURES:
        return False
    return not any(_is_alarming(name) for name in names)

MAX_RESULTS = 5

# Age bands used by the knowledge base's age multipliers.
AGE_BANDS = ((12, "child"), (40, "young"), (60, "middle"))

# A measured temperature is evidence like any reported symptom.
FEVER_C = 38.0
# 102 °F, the line the interview's temperature question also draws.
HIGH_FEVER_C = 38.9
NORMAL_C = 37.5

# A factor this large is worth telling the patient as a reason.
REASON_MIN_FACTOR = 1.3
# Room for a cause the knowledge base does not hold, in score units: a lone
# match on one symptom stays "possible", a full picture barely notices it.
OTHER_CAUSE_SCORE = 0.75

# Likely causes shown to the patient: never more than three, never one below
# this chance, and never on a single piece of evidence.
LIKELY_CAUSE_LIMIT = 3
LIKELY_CAUSE_MIN_CHANCE = 0.10
LIKELY_CAUSE_MIN_EVIDENCE = 2


# How often a patient with the condition has one of its listed symptoms: from
# 0.1 for a symptom the condition does not list, up to 0.7 for one of its
# strongest features (weight 3). The interview's question choice uses the
# same numbers, so a "no" moves the chances as much as it expected.
SYMPTOM_YES_BASE = 0.1
SYMPTOM_YES_SPAN = 0.6
STRONG_WEIGHT = 3.0
# A symptom the patient has that a condition does not explain counts against
# it; vague complaints that go with almost any illness count only a little.
UNEXPLAINED_FACTOR = 0.4
VAGUE_UNEXPLAINED_FACTOR = 0.85
VAGUE_SYMPTOMS = frozenset({
    "fatigue", "weakness", "loss_of_appetite", "body_ache", "headache", "nausea",
    "dizziness", "sweating", "fever",
})


def answer_options(question_id: str) -> list[str]:
    """The real answers a history question offers ("unknown" says nothing)."""
    from .history_taking import REGISTRY

    question = REGISTRY.get(question_id)
    return [o["value"] for o in question.options if o["value"] != "unknown"] if question else []


def answer_likelihoods(table: dict, question_id: str) -> dict[str, float]:
    """P(answer | condition): the condition's multipliers, normalised over the options."""
    options = answer_options(question_id)
    total = sum(table.get(option, 1.0) for option in options)
    return {option: table.get(option, 1.0) / total for option in options} if total else {}


def answer_ratio(table: dict, question_id: str, value: Optional[str]) -> float:
    """How much an answer moves a condition, against one with no view on it.

    The multipliers say which answers fit the condition; normalised, the
    answers that do not fit count a little against it, so a "no" to chills
    counts against malaria as a yes counts for it. The question chooser uses
    the same numbers, so it expects what the scoring will do.
    """
    likelihoods = answer_likelihoods(table, question_id)
    if value not in likelihoods:
        return 1.0
    return likelihoods[value] * len(likelihoods)


def symptom_yes(entry: dict, symptom: str) -> float:
    weight = entry["supporting"].get(symptom, 0.0)
    return SYMPTOM_YES_BASE + SYMPTOM_YES_SPAN * min(weight / STRONG_WEIGHT, 1.0)


def age_band(age: Optional[int]) -> Optional[str]:
    if age is None:
        return None
    return next((name for limit, name in AGE_BANDS if age < limit), "older")


def apply_temperature(result, temperature_c: Optional[float]) -> None:
    """Count a measured temperature as fever, high fever or no fever."""
    if temperature_c is None:
        return
    present = []
    if temperature_c >= FEVER_C:
        present.append("fever")
    if temperature_c >= HIGH_FEVER_C:
        present.append("high_fever")
    for name in present:
        if name not in result.symptoms:
            result.symptoms.append(name)
        if name in result.negated_symptoms:
            result.negated_symptoms.remove(name)
    # A normal reading now does not undo a fever the patient described: it
    # may have come and gone. For the same reason a moderate reading leaves a
    # high fever open rather than denying it.
    denied = []
    if temperature_c < NORMAL_C and not set(result.symptoms) & {"fever", "high_fever"}:
        denied = ["fever", "high_fever"]
    for name in denied:
        if name not in result.negated_symptoms:
            result.negated_symptoms.append(name)


def _seasonal_multiplier(condition_key: str, month: Optional[int]) -> float:
    if month is None:
        return 1.0
    return SEASONAL_PRIOR.get(condition_key, {}).get(month, 1.0)


def _duration_factor(entry: dict, duration_days: Optional[int]) -> float:
    """Some conditions are defined partly by how long symptoms have lasted."""
    span = entry.get("duration")
    if span:
        if duration_days is None:
            return 1.0
        return 1.5 if span[0] <= duration_days <= span[1] else 0.4
    minimum = entry.get("duration_days_min")
    if minimum is None:
        return 1.0
    if duration_days is None:
        # Duration unknown: neither reward nor heavily penalise.
        return 0.85
    if duration_days >= minimum:
        return 1.6
    # Present but too recent to fit the pattern.
    return 0.3


def _score_condition(
    key: str,
    entry: dict,
    symptoms: set[str],
    duration_days: Optional[int],
    month: Optional[int],
    absent: set[str],
    age: Optional[int] = None,
    answers: Optional[dict] = None,
) -> Optional[dict]:
    required = entry.get("required") or []
    if required and not any(name in symptoms for name in required):
        return None

    supporting = entry.get("supporting", {})
    matched = {name: w for name, w in supporting.items() if name in symptoms}
    if not matched:
        return None

    raw = sum(matched.values())

    # Coverage rewards a condition whose full picture is present over one that
    # merely shares a single common symptom. Square-rooted so that a broad
    # condition is not unfairly penalised for having many optional features.
    total_weight = sum(supporting.values()) or 1.0
    coverage = (raw / total_weight) ** 0.5

    excluding = entry.get("excluding") or []
    contradictions = [name for name in excluding if name in symptoms]
    # An explicit denial is evidence. Missing answers are simply unknown,
    # and a denied supporting symptom never rules out a condition by itself:
    # a "no" to one of its strongest features leaves a third of the score.
    denied_factor = 1.0
    for name in supporting:
        if name in absent:
            denied_factor *= (1 - symptom_yes(entry, name)) / (1 - SYMPTOM_YES_BASE)
    penalty = (0.55 ** len(contradictions)) * denied_factor
    for name in symptoms:
        if name not in supporting:
            penalty *= VAGUE_UNEXPLAINED_FACTOR if name in VAGUE_SYMPTOMS else UNEXPLAINED_FACTOR

    band = age_band(age)
    age_factor = entry.get("age", {}).get(band, 1.0) if band else 1.0
    answer_factor, answer_hits = 1.0, []
    for question, table in entry.get("answers", {}).items():
        factor = answer_ratio(table, question, (answers or {}).get(question))
        answer_factor *= factor
        if factor >= REASON_MIN_FACTOR:
            answer_hits.append(question)
    duration_factor = _duration_factor(entry, duration_days)

    score = (
        raw
        * coverage
        * entry.get("prior", 1.0)
        * _seasonal_multiplier(key, month)
        * duration_factor
        * penalty
        * age_factor
        * answer_factor
    )

    return {
        "key": key,
        "score": score,
        "matched": sorted(matched, key=lambda n: -matched[n]),
        "contradicted_by": contradictions,
        "is_red_flag": bool(entry.get("red_flag")),
        "age_factor": age_factor,
        "duration_fit": bool(entry.get("duration")) and duration_factor > 1,
        "answer_hits": answer_hits,
    }


def differential(
    symptoms: list[str],
    duration_days: Optional[int] = None,
    age: Optional[int] = None,
    now: Optional[datetime] = None,
    *,
    negated_symptoms: list[str] | None = None,
    answers: dict | None = None,
) -> list[dict]:
    """Rank plausible conditions for a set of extracted symptoms."""
    if not symptoms:
        return []

    symptom_set = set(symptoms)
    absent = set(negated_symptoms or ()) - symptom_set
    month = (now or datetime.now(timezone.utc)).month

    scored = []
    for key, entry in CONDITIONS.items():
        result = _score_condition(key, entry, symptom_set, duration_days, month, absent, age, answers)
        if result:
            scored.append(result)

    if not scored:
        return []

    scored.sort(key=lambda item: -item["score"])
    top = scored[0]["score"]

    # Surface the most time-critical red flag first when several are close in
    # score. A patient scanning the list should not have to read to the bottom
    # to find the possibility that would kill them.
    def display_order(item):
        entry = CONDITIONS[item["key"]]
        acuity = entry.get("acuity", 9) if item["is_red_flag"] else 9
        return (acuity, -item["score"])

    scored.sort(key=display_order)

    kept = []
    for item in scored:
        relative = item["score"] / top if top else 0.0
        is_significant = relative >= RELATIVE_CUTOFF

        if item["is_red_flag"]:
            # Serious conditions are held to an evidence bar regardless of how
            # they scored, unless the single symptom driving them is itself an
            # alarming one.
            enough_features = len(item["matched"]) >= RED_FLAG_MIN_FEATURES
            if not enough_features and not any(
                _is_alarming(name) for name in item["matched"]
            ):
                continue
            if is_significant or item["score"] >= RED_FLAG_MIN_SCORE:
                kept.append((item, relative))
            continue

        if is_significant:
            kept.append((item, relative))

    kept = kept[:MAX_RESULTS]

    # Normalise across what survived so the reported confidence reflects the
    # choice actually being presented.
    total = sum(item["score"] for item, _ in kept) or 1.0

    output = []
    for item, relative in kept:
        entry = CONDITIONS[item["key"]]
        output.append(
            {
                "condition": item["key"],
                "name_en": entry["en"],
                "name_bn": entry["bn"],
                "specialty": entry["specialty"],
                "likelihood": round(item["score"] / total, 3),
                "relative_to_top": round(relative, 3),
                "matched_symptoms": item["matched"],
                "contradicted_by": item["contradicted_by"],
                "is_red_flag": item["is_red_flag"],
                "acuity": entry.get("acuity", 9),
                "advice_en": entry.get("advice_en", ""),
                "advice_bn": entry.get("advice_bn", ""),
            }
        )
    return output

def differential_with_provenance(
    symptoms: list[str],
    duration_days: Optional[int] = None,
    age: Optional[int] = None,
    now: Optional[datetime] = None,
    *,
    negated_symptoms: list[str] | None = None,
    answers: dict | None = None,
) -> tuple[list[dict], dict]:
    """The differential, with the learned ranker's contribution described.

    The deterministic ranking is computed first and unchanged. The learned
    ranker is then allowed to reorder the candidates it already contains: it
    can promote a condition the rules found, but it cannot introduce one the
    rules did not consider, and it cannot move a red flag out of its
    time-critical position.

    The second element of the returned pair says what the learned layer did,
    so a clinician can tell a rule-derived ranking from a model-assisted one.
    """
    candidates = differential(symptoms, duration_days, age, now, negated_symptoms=negated_symptoms, answers=answers)
    if not candidates:
        return candidates, {"model_used": False}

    ordered, provenance = rank_conditions(candidates, symptoms)
    return ordered, provenance

def recommended_specialty(results: list[dict]) -> Optional[str]:
    """Specialty to route to.

    A red-flag condition decides the referral even when a benign condition
    scores higher: the cost of routing a possible heart attack to a general
    physician is not comparable to the cost of the reverse.

    Where several red flags are plausible — chest pain with breathlessness
    fits both a heart attack and an asthma attack — the most time-critical one
    wins the referral regardless of which scored higher. Likelihood is the
    wrong tiebreaker when the outcomes differ by this much.
    """
    if not results:
        return None

    red_flags = [item for item in results if item["is_red_flag"]]
    if red_flags:
        red_flags.sort(key=lambda item: (item["acuity"], -item["likelihood"]))
        return red_flags[0]["specialty"]

    return results[0]["specialty"]


def has_dengue_pattern(symptoms: set[str]) -> bool:
    fever = bool(symptoms & {"fever", "high_fever"})
    rash = bool(symptoms & {"skin_rash", "rash"})
    aches = bool(symptoms & {"body_ache", "joint_pain"})
    eye_pain = "eye_pain" in symptoms
    return fever and sum((rash, aches, eye_pain)) >= 2


def patient_differential(results: list[dict], symptoms: set[str], duration_days: int | None) -> list[dict]:
    """Expose supported possibilities without turning their catalogue advice into patient instructions."""
    if is_underdetermined(symptoms) or symptoms <= {"abdominal_pain", "fever", "high_fever"}:
        return []
    candidates = []
    for item in results:
        matched = set(item["matched_symptoms"])
        key = item["condition"]
        if item["contradicted_by"] or (len(matched) < 2 and not any(map(_is_alarming, matched))):
            continue
        if key in {"typhoid", "malaria"}:
            continue
        if key == "dengue" and not has_dengue_pattern(symptoms):
            continue
        if key == "chikungunya" and "joint_pain" not in symptoms:
            continue
        if key == "influenza" and not symptoms & {"cough", "sore_throat", "runny_nose"}:
            continue
        if key == "acute_gastroenteritis" and not symptoms & {"diarrhea", "vomiting"}:
            continue
        if key == "upper_gi_bleed" and not symptoms & {"bloody_stool", "blood_vomiting"}:
            continue
        if key == "appendicitis" and not {"abdominal_pain", "vomiting"} <= symptoms:
            continue
        minimum = CONDITIONS[key].get("duration_days_min")
        if minimum and (duration_days is None or duration_days < minimum):
            continue
        candidates.append({**item, "advice_en": "", "advice_bn": ""})
    # A different model score does not distinguish labels supported by
    # exactly the same observations. Withhold that group from patient output.
    evidence_counts = Counter(frozenset(item["matched_symptoms"]) for item in candidates)
    return [
        item for item in candidates
        if evidence_counts[frozenset(item["matched_symptoms"])] == 1
    ]


_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

# How a yes answer reads as a reason.
_YES_REASONS = {
    "hx:chest:radiation": ("the pain spreads to the arm, jaw, neck or back", "ব্যথা হাত, চোয়াল, ঘাড় বা পিঠে ছড়ায়"),
    "hx:chest:exertion": ("worse when walking or climbing stairs", "হাঁটলে বা সিঁড়ি উঠলে বাড়ে"),
    "hx:fever:chills": ("shivering with the fever", "জ্বরের সঙ্গে কাঁপুনি"),
    "hx:breath:exertion_only": ("breathless only on effort", "শুধু পরিশ্রমে শ্বাসকষ্ট"),
    "hx:gut:shared_food": ("others who ate the same food are ill", "একই খাবার খাওয়া অন্যরাও অসুস্থ"),
    "hx:urine:flank": ("pain in the side below the ribs", "পাঁজরের নিচে পাশে ব্যথা"),
    "hx:msk:injury": ("started after an injury or lifting", "আঘাত বা ভারী কিছু তোলার পর শুরু"),
    "hx:msk:radiation": ("the pain shoots down the leg or arm", "ব্যথা পা বা হাতে নেমে যায়"),
    "hx:msk:night": ("worse at night or at rest", "রাতে বা বিশ্রামে বাড়ে"),
    "hx:skin:spreading": ("the rash is spreading", "র‍্যাশ ছড়াচ্ছে"),
    "hx:dizzy:fainted": ("fainted", "অজ্ঞান হয়েছিলেন"),
    "hx:throat:white_patches": ("white patches in the throat", "গলার পেছনে সাদা দাগ"),
    "hx:eye:red": ("red eye", "চোখ লাল"),
    "hx:fatigue:blood_loss": ("blood loss (black stools or heavy bleeding)", "রক্তক্ষরণ (কালো পায়খানা বা অনেক রক্তপাত)"),
    "pregnant": ("could be pregnant", "গর্ভবতী হতে পারেন"),
}

# What a choice answer is about, so "lower right" reads as belly pain.
_CHOICE_SUBJECTS = {
    "hx:abdomen:site": ("belly pain", "পেটে ব্যথা"),
    "hx:abdomen:pattern": ("belly pain", "পেটে ব্যথা"),
    "hx:chest:site": ("chest pain", "বুকে ব্যথা"),
    "hx:chest:character": ("chest pain", "বুকে ব্যথা"),
    "hx:headache:site": ("headache", "মাথাব্যথা"),
    "hx:headache:character": ("headache", "মাথাব্যথা"),
    "hx:fever:pattern": ("fever", "জ্বর"),
    "hx:cough:sputum": ("cough", "কাশি"),
    "hx:breath:onset": ("breathlessness", "শ্বাসকষ্ট"),
    "hx:gut:frequency": ("times a day", "দিনে কতবার"),
    "hx:dizzy:type": ("dizziness", "মাথা ঘোরা"),
    "severity": ("how bad", "কষ্টের মাত্রা"),
    "course": ("since it started", "শুরুর পর থেকে"),
    "sex": ("sex", "লিঙ্গ"),
    "chronic_conditions": ("long-term illness", "দীর্ঘমেয়াদি রোগ"),
}


def _answer_reason(question_id: str, value: str) -> dict:
    from .history_taking import REGISTRY

    if question_id in _YES_REASONS and value == "yes":
        en, bn = _YES_REASONS[question_id]
        return {"en": en, "bn": bn}
    question = REGISTRY.get(question_id)
    option = next((o for o in (question.options if question else ()) if o["value"] == value), None)
    label_en = option["label_en"] if option else value.replace("_", " ")
    label_bn = option["label_bn"] if option else value
    subject_en, subject_bn = _CHOICE_SUBJECTS.get(question_id, ("", ""))
    if not subject_en:
        return {"en": label_en, "bn": label_bn}
    return {"en": f"{subject_en}: {label_en.lower()}", "bn": f"{subject_bn}: {label_bn}"}


def _reasons(item: dict, *, age, duration_days, answers, temperature_c) -> list[dict]:
    reasons = []
    measured = temperature_c is not None and temperature_c >= FEVER_C
    for name in item["matched"]:
        if name in {"fever", "high_fever"} and measured:
            text = f"{temperature_c:g}"
            reason = {"en": f"temperature {text} °C", "bn": f"তাপমাত্রা {text.translate(_BN_DIGITS)} °সে"}
        else:
            labels = SYMPTOMS.get(name, {})
            reason = {"en": (labels.get("en") or [name.replace("_", " ")])[0],
                      "bn": (labels.get("bn") or [name])[0]}
        if reason not in reasons:
            reasons.append(reason)
    if age is not None and item["age_factor"] >= REASON_MIN_FACTOR:
        reasons.append({"en": f"age {age}", "bn": f"বয়স {str(age).translate(_BN_DIGITS)}"})
    if item["duration_fit"]:
        reasons.append({"en": f"{duration_days} days", "bn": f"{str(duration_days).translate(_BN_DIGITS)} দিন"})
    for question_id in item["answer_hits"]:
        reasons.append(_answer_reason(question_id, (answers or {})[question_id]))
    return reasons


def condition_chances(
    symptoms,
    negated=None,
    *,
    age: Optional[int] = None,
    duration_days: Optional[int] = None,
    answers: Optional[dict] = None,
    temperature_c: Optional[float] = None,
    now: Optional[datetime] = None,
) -> list[dict]:
    """Every condition the evidence supports, with its chance and why.

    The chances leave a share for a cause outside the knowledge base, so they
    add up to a little less than one.
    """
    symptom_set = set(symptoms)
    absent = set(negated or ()) - symptom_set
    month = (now or datetime.now(timezone.utc)).month
    scored = [
        result for key, entry in CONDITIONS.items()
        if (result := _score_condition(key, entry, symptom_set, duration_days, month, absent, age, answers))
    ]
    if not scored:
        return []
    total = sum(item["score"] for item in scored) + OTHER_CAUSE_SCORE
    chances = []
    for item in sorted(scored, key=lambda row: -row["score"]):
        entry = CONDITIONS[item["key"]]
        chances.append({
            "condition": item["key"],
            "name_en": entry["en"],
            "name_bn": entry["bn"],
            "specialty": entry["specialty"],
            "is_red_flag": item["is_red_flag"],
            "chance": item["score"] / total,
            "reasons": _reasons(item, age=age, duration_days=duration_days, answers=answers,
                                temperature_c=temperature_c),
            # Symptoms and answers only: age and days alone name nothing.
            "clinical_evidence": len(set(item["matched"])) + len(item["answer_hits"]),
        })
    return chances


def likely_causes(chances: list[dict]) -> list[dict]:
    """The causes worth naming to the patient, with a rough chance each."""
    # Age and duration sharpen the chances but are no evidence of a cause on
    # their own: "ear pain" at six is not "middle ear infection, about 90%".
    if not chances or chances[0].get("clinical_evidence", 0) < LIKELY_CAUSE_MIN_EVIDENCE:
        return []
    causes = []
    for item in chances[:LIKELY_CAUSE_LIMIT]:
        if item["chance"] < LIKELY_CAUSE_MIN_CHANCE:
            break
        causes.append({**item, "chance": max(LIKELY_CAUSE_MIN_CHANCE, round(item["chance"] * 20) / 20)})
    return causes
