# -*- coding: utf-8 -*-
"""Deterministic bilingual triage service.

Pipeline:

    raw note -> lexicon entity extraction -> red-flag safety check
             -> condition rules -> triage response

Symptom recognition uses the shared BanglaMed-AI lexicon, so Bangla
("শ্বাস নিতে কষ্ট"), Banglish ("shash nite koshto") and English
("breathing difficulty") phrasings of the same complaint all resolve to the
same canonical symptom. Emergency escalation comes from the single red-flag
table in ``app.ai.safety`` and can only raise severity, never lower it.
"""
from typing import Optional

from app.ai.differential import apply_temperature, condition_chances, differential_with_provenance, likely_causes
from app.ai.differential import is_underdetermined, patient_differential, recommended_specialty
from app.ai.dialogue import response_evidence
from app.ai.lexicon import SYMPTOMS
from app.ai.extraction import extract
from app.ai.llm_extraction import extract_with_llm, is_enabled as llm_is_enabled
from app.ai.follow_up import (
    CURATED_QUESTIONS, age_context_question, apply_interview_answers, interview_safety_flags,
)
from app.ai.history_taking import REGISTRY, history_floor, history_summary
from app.ai.guidance_sources import retrieve_guidance_sources
from app.ai.ranking import discovery_tier
from app.modules.symptom_checker.rules import (
    CONDITION_RULES,
    LEVEL_TO_SEVERITY,
    SEVERITY_PRIORITY,
)
from app.schemas.symptom_checker import SymptomResponse
from app.schemas.triage import TriageLevel, TriageRequest, TriageResponse


CLINICAL_DISCLAIMER = (
    "This result is decision support, not a diagnosis. If symptoms are severe "
    "or worsening, seek care from a qualified healthcare professional."
)

CLINICAL_DISCLAIMER_BN = (
    "এই ফলাফল সিদ্ধান্ত-সহায়ক তথ্য, কোনো রোগ নির্ণয় নয়। উপসর্গ তীব্র হলে বা "
    "বাড়তে থাকলে দ্রুত রেজিস্টার্ড চিকিৎসকের পরামর্শ নিন।"
)

EMERGENCY_ADVICE = (
    "Go to the nearest hospital emergency department now, or call an ambulance."
)
EMERGENCY_ADVICE_BN = (
    "এখনই নিকটস্থ হাসপাতালের জরুরি বিভাগে যান অথবা অ্যাম্বুলেন্স ডাকুন।"
)

def _readable(symptom_id: str) -> str:
    """Human-readable label for a canonical symptom id."""
    entry = SYMPTOMS.get(symptom_id)
    if entry and entry["en"]:
        return entry["en"][0]
    return symptom_id.replace("_", " ")


def _specialty_for(symptom_ids: list[str]) -> str:
    """Highest-acuity symptom decides the specialty."""
    ranked = sorted(
        symptom_ids,
        key=lambda s: SYMPTOMS[s]["level"] if s in SYMPTOMS else 0,
        reverse=True,
    )
    for symptom_id in ranked:
        entry = SYMPTOMS.get(symptom_id)
        if entry:
            return entry["specialty"]
    return "General Physician"


def _rule_matches(rule: dict, found: set) -> list[str]:
    matched = [s for s in rule["symptoms"] if s in found]
    if rule["match"] == "all":
        return matched if len(matched) == len(rule["symptoms"]) else []
    return matched


def _confidence(rule: dict, matched_count: int) -> int:
    total = len(rule["symptoms"])
    if total == 0:
        return 0
    coverage = matched_count / total
    if rule["match"] == "all":
        return min(95, round(75 + (20 * coverage)))
    return min(90, round(55 + (35 * coverage)))


def _baseline_from_lexicon(found: list[str]) -> Optional[int]:
    """Fallback severity: the highest base level among recognised symptoms."""
    levels = [SYMPTOMS[s]["level"] for s in found if s in SYMPTOMS]
    return max(levels) if levels else None


def _headline(conditions: list[dict]) -> Optional[dict]:
    """The condition to name at the top of the result.

    The differential is ordered so the most time-critical possibility is read
    first, which is right for the list but wrong for the headline: it made a
    25% appendicitis the title while a 39% ulcer sat below it. The headline
    states what is most likely; the ordered list still carries the warning.
    """

    if not conditions:
        return None
    return max(conditions, key=lambda item: item.get("likelihood", 0))


# Severities at which a consultation is genuinely warranted. Below this the
# honest advice is to watch and rest: telling someone with a mild sore throat
# to see a specialist wastes their money and teaches them to ignore the app
# when it does matter.
_DOCTOR_FROM_SEVERITY = {"GP_VISIT", "SPECIALIST", "EMERGENCY"}

_SELF_CARE_NOTE_EN = (
    "This does not look like something that needs a doctor right now. "
    "Rest, drink enough water, and watch how it changes. See a doctor if it "
    "lasts more than three days, gets worse, or a new symptom appears."
)
_SELF_CARE_NOTE_BN = (
    "এখনই ডাক্তার দেখানোর মতো কিছু মনে হচ্ছে না। বিশ্রাম নিন, পর্যাপ্ত পানি "
    "পান করুন এবং লক্ষণ কেমন থাকে খেয়াল রাখুন। তিন দিনের বেশি স্থায়ী হলে, "
    "বাড়তে থাকলে বা নতুন কোনো উপসর্গ দেখা দিলে ডাক্তার দেখান।"
)

_GENERAL_CAUSE_EN = "Common causes for this symptom"
_GENERAL_CAUSE_BN = "এই উপসর্গের সাধারণ কারণসমূহ"


def _needs_doctor(severity: str) -> bool:
    return severity in _DOCTOR_FROM_SEVERITY


def _uncertainty(confidence: int, matched_count: int, thin: bool = False) -> tuple:
    low = confidence < 60 or matched_count == 0 or thin
    if confidence >= 85:
        return "high", low, (
            "The symptom pattern is comparatively clear, but this remains "
            "decision support rather than a diagnosis.",
            "লক্ষণগুলোর ধরন তুলনামূলক স্পষ্ট, তবে এটি এখনও রোগ নির্ণয় নয় "
            "বরং সিদ্ধান্ত-সহায়ক তথ্য।",
        )
    if confidence >= 60:
        return "moderate", low, (
            "The result is suggestive, not certain. A clinician should confirm "
            "the presentation and clinical context.",
            "ফলটি সম্ভাব্য নির্দেশনা দেয়, নিশ্চিত নয়। চিকিৎসককে লক্ষণ ও "
            "সামগ্রিক পরিস্থিতি নিশ্চিত করতে হবে।",
        )
    return "low", True, (
        "The wording is insufficient or ambiguous. Obtain a clinician review "
        "instead of treating this as a diagnosis.",
        "লেখাটি অপর্যাপ্ত বা অস্পষ্ট হতে পারে। এটি রোগ নির্ণয় হিসেবে "
        "নেবেন না; চিকিৎসকের পর্যালোচনা নিন।",
    )


def triage_symptoms(request: TriageRequest, *, use_llm: bool = True) -> TriageResponse:
    """Triage the note, then let the interview history raise (never lower) it."""
    response = _triage_symptoms(request, use_llm=use_llm)
    entities = extract(request.symptoms)
    apply_interview_answers(entities, request.answers)
    # A measured temperature is evidence; floors can only raise the level.
    apply_temperature(entities, request.temperature_c)
    floors = history_floor(set(entities.symptoms), request.answers, entities.duration_days)
    response.history = history_summary(request.answers, {**REGISTRY, **CURATED_QUESTIONS})
    response.history_findings = floors
    if response.triage_level == TriageLevel.EMERGENCY:
        return response
    _name_likely_causes(response, request, entities)
    for floor in floors:
        if SEVERITY_PRIORITY[floor["level"]] > SEVERITY_PRIORITY[response.triage_level.value]:
            response.triage_level = TriageLevel(floor["level"])
        response.urgent_in_person = response.urgent_in_person or floor["urgent_in_person"]
        response.advice = f"{response.advice} {floor['en']}".strip()
        response.advice_bn = f"{response.advice_bn} {floor['bn']}".strip()
    if floors and _needs_doctor(response.triage_level.value):
        response.needs_doctor = True
        response.self_care_note = response.self_care_note_bn = ""
    return response


# A likely cause this far ahead names the result instead of a rule label.
HEADLINE_CHANCE = 0.5


def _name_likely_causes(response: TriageResponse, request: TriageRequest, entities) -> None:
    """Add the likely causes; they change the wording, never the level."""
    age = request.age_years if request.age_years is not None else entities.age
    chances = condition_chances(
        entities.symptoms, entities.negated_symptoms, age=age, duration_days=entities.duration_days,
        answers=request.answers, temperature_c=request.temperature_c,
    )
    response.likely_causes = likely_causes(chances)
    top = response.likely_causes[0] if response.likely_causes else None
    if top and top["chance"] >= HEADLINE_CHANCE:
        response.possible_condition = top["name_en"]
        response.possible_condition_bn = top["name_bn"]
        response.is_underdetermined = False


def _triage_symptoms(request: TriageRequest, *, use_llm: bool = True) -> TriageResponse:
    result = extract(request.symptoms)
    provenance = {"llm_used": False}
    llm_available = use_llm and llm_is_enabled()
    if use_llm:
        provenance.update(
            llm_available=llm_available,
            rule_symptoms=list(result.symptoms),
        )
    apply_interview_answers(result, request.answers)
    age = request.age_years if request.age_years is not None else result.age
    flags = interview_safety_flags(result, request.answers, age, request.temperature_c)

    # An explicit red flag can route immediately. When the rules need more
    # context, extracted model facts still pass through the same safety gate.
    if not flags and llm_available:
        result, provenance = extract_with_llm(request.symptoms)
        apply_interview_answers(
            result, request.answers, confirmed_symptoms=provenance.get("rule_symptoms"),
        )
        age = request.age_years if request.age_years is not None else result.age
        flags = interview_safety_flags(result, request.answers, age, request.temperature_c)

    found = result.symptoms
    found_set = set(found)
    absent = sorted(set(result.negated_symptoms) - found_set)
    provenance["llm_added_symptoms"] = [
        item for item in provenance.get("llm_added_symptoms", ()) if item in found_set
    ]

    understanding = dict(provenance)
    understanding["response_evidence"] = response_evidence(
        request.symptoms, result, age, request.answers, emergency=bool(flags),
    )

    if flags:
        band, low, notes = _uncertainty(99, len(found))
        return TriageResponse(
            triage_level=TriageLevel.EMERGENCY,
            possible_condition=flags[0]["en"],
            possible_condition_bn=flags[0]["bn"],
            recommended_specialty="Emergency Medicine",
            confidence=99,
            matched_symptoms=[_readable(s) for s in found],
            reported_absent_symptoms=absent,
            safety_flags=[f["flag"] for f in flags],
            differential=[],
            advice=EMERGENCY_ADVICE,
            advice_bn=EMERGENCY_ADVICE_BN,
            disclaimer=CLINICAL_DISCLAIMER,
            disclaimer_bn=CLINICAL_DISCLAIMER_BN,
            understanding=understanding,
            evidence_sources=retrieve_guidance_sources(
                symptoms=found,
                safety_flags=[flag["flag"] for flag in flags],
                possible_condition=flags[0]["en"],
            ),
            confidence_band=band,
            uncertainty_note=notes[0],
            uncertainty_note_bn=notes[1],
            low_confidence=low,
        )

    # Advisory rankings and broader discovery are needed only after the
    # emergency gate. They cannot change a confirmed red-flag response.
    conditions, ranking_provenance = differential_with_provenance(
        found, duration_days=result.duration_days, age=age, negated_symptoms=absent,
    )
    conditions = patient_differential(conditions, found_set, result.duration_days)
    discovery = discovery_tier(request.symptoms)
    understanding.update(ranking=ranking_provenance, discovery=discovery)

    # ---- Condition rules -------------------------------------------------
    candidates = []
    for rule in CONDITION_RULES:
        matched = _rule_matches(rule, found_set)
        if matched:
            candidates.append((SEVERITY_PRIORITY[rule["severity"]], len(matched), rule, matched))

    if "abdominal_pain" in found_set and found_set & {"fever", "high_fever"}:
        urgency = request.answers.get("abdominal_progression") == "yes"
        abdominal_rule = {
            "code": "ABDOMINAL_PAIN_WITH_FEVER",
            "severity": "SPECIALIST" if urgency else "GP_VISIT",
            "condition": "Abdominal pain with fever needs assessment",
            "condition_bn": "জ্বরের সঙ্গে পেটব্যথা",
            "specialty": "General Physician",
            "advice": "Get an in-person assessment today. If the pain becomes severe, seek emergency care.",
            "advice_bn": "আজই সরাসরি চিকিৎসকের কাছে মূল্যায়ন করান। ব্যথা তীব্র হলে জরুরি বিভাগে যান।",
        }
        candidates.insert(0, (SEVERITY_PRIORITY[abdominal_rule["severity"]], 2, abdominal_rule, ["abdominal_pain", "fever"]))

    fever = found_set & {"fever", "high_fever"}
    bowel_in_person = bool(found_set & {"bloody_stool"}) or request.answers.get("diarrhea_hydration") == "yes"
    if "diarrhea" in found_set and (fever or bowel_in_person or (result.duration_days or 0) >= 3):
        bowel_rule = {
            "code": "DIARRHEA_NEEDS_REVIEW",
            "severity": "SPECIALIST" if bowel_in_person else "GP_VISIT",
            "condition": "Diarrhoea with fever" if fever else "Diarrhoea needs assessment",
            "condition_bn": "জ্বরের সঙ্গে পাতলা পায়খানা" if fever else "পাতলা পায়খানার মূল্যায়ন প্রয়োজন",
            "specialty": "Paediatrics" if age is not None and age < 5 else "General Physician",
            "advice": "Get an in-person assessment today. If you can drink, take small sips of oral rehydration solution.",
            "advice_bn": "আজই সরাসরি চিকিৎসকের কাছে মূল্যায়ন করান। পান করতে পারলে অল্প অল্প করে খাবার স্যালাইন পান করুন।",
        }
        matched = sorted(fever | {"diarrhea"})
        candidates.insert(0, (SEVERITY_PRIORITY[bowel_rule["severity"]], len(matched), bowel_rule, matched))

    age_question = age_context_question(found_set, age)
    if age_question and request.answers.get(age_question.id) == "yes":
        child = age < 5
        age_rule = {
            "code": "AGE_SPECIFIC_REVIEW",
            "severity": "GP_VISIT",
            "condition": "Reduced fluid intake or urine output" if child else "Respiratory symptoms need clinical review",
            "condition_bn": "পান করা বা প্রস্রাব কমে গেছে" if child else "শ্বাসতন্ত্রের উপসর্গ চিকিৎসককে জানান",
            "specialty": "Paediatrics" if child else "General Physician",
            "advice": "Contact a clinician today and mention this change." if child else "Contact a clinician for an assessment and mention the condition you reported.",
            "advice_bn": "আজই চিকিৎসকের সঙ্গে যোগাযোগ করে এই পরিবর্তনটি জানান।" if child else "চিকিৎসকের সঙ্গে যোগাযোগ করে আপনার বলা অবস্থার কথাও জানান।",
        }
        candidates.insert(0, (SEVERITY_PRIORITY["GP_VISIT"], len(found), age_rule, found))

    if candidates:
        _, _, rule, matched = max(candidates, key=lambda c: (c[0], c[1]))
        severity = rule["severity"]

        # A recognised symptom with a higher base acuity than the matched rule
        # escalates the outcome; triage never under-calls a known symptom.
        baseline = _baseline_from_lexicon(found)
        if baseline and baseline > SEVERITY_PRIORITY[severity]:
            severity = LEVEL_TO_SEVERITY[baseline]

        # A named condition from the differential is more useful to a patient
        # than a rule label like "Fever requiring assessment", but only when
        # the differential is actually confident about it.
        nonspecific_fever_cough = rule["code"] == "RESPIRATORY_INFECTION" and found_set <= {
            "fever", "high_fever", "cough", "sore_throat", "runny_nose",
        }
        age_review = rule["code"] == "AGE_SPECIFIC_REVIEW"
        abdominal_review = rule["code"] == "ABDOMINAL_PAIN_WITH_FEVER"
        bowel_review = rule["code"] == "DIARRHEA_NEEDS_REVIEW"
        focused_review = nonspecific_fever_cough or age_review or abdominal_review or bowel_review
        thin = is_underdetermined(found) or not conditions or focused_review
        top = _headline(conditions)
        use_differential = bool(top and top["likelihood"] >= 0.45 and not thin)

        condition_en = top["name_en"] if use_differential else rule["condition"]
        condition_bn = top["name_bn"] if use_differential else rule["condition_bn"]

        if focused_review or not _needs_doctor(severity):
            referral = rule["specialty"]
        else:
            referral = recommended_specialty(
                [item for item in conditions if severity == "SPECIALIST" or not item["is_red_flag"]],
            )
        if not referral:
            referral = (
                _specialty_for(found)
                if severity != rule["severity"]
                else rule["specialty"]
            )

        confidence = 55 if thin else _confidence(rule, len(matched))
        band, low, notes = _uncertainty(confidence, len(matched), thin)
        return TriageResponse(
            triage_level=TriageLevel(severity),
            possible_condition=condition_en,
            possible_condition_bn=condition_bn,
            recommended_specialty=referral,
            confidence=confidence,
            confidence_band=band,
            uncertainty_note=notes[0],
            uncertainty_note_bn=notes[1],
            low_confidence=low,
            matched_symptoms=[_readable(s) for s in found],
            reported_absent_symptoms=absent,
            safety_flags=[],
            differential=[] if focused_review else conditions,
            advice=rule["advice"],
            advice_bn=rule["advice_bn"],
            disclaimer=CLINICAL_DISCLAIMER,
            disclaimer_bn=CLINICAL_DISCLAIMER_BN,
            understanding=understanding,
            evidence_sources=retrieve_guidance_sources(
                symptoms=found, safety_flags=[], possible_condition=condition_en,
            ),
            needs_doctor=_needs_doctor(severity),
            self_care_note=(
                "" if _needs_doctor(severity) else _SELF_CARE_NOTE_EN
            ),
            self_care_note_bn=(
                "" if _needs_doctor(severity) else _SELF_CARE_NOTE_BN
            ),
            is_underdetermined=thin,
            urgent_in_person=(abdominal_review and request.answers.get("abdominal_progression") == "yes")
            or (bowel_review and bowel_in_person),
        )

    # ---- Recognised symptoms but no rule: use lexicon acuity -------------
    baseline = _baseline_from_lexicon(found)
    if baseline:
        severity = LEVEL_TO_SEVERITY[baseline]
        headline = _headline(conditions)
        thin = is_underdetermined(found) or not conditions
        band, low, notes = _uncertainty(60, len(found), thin)
        return TriageResponse(
            triage_level=TriageLevel(severity),
            possible_condition=(
                _GENERAL_CAUSE_EN
                if thin
                else (
                    headline["name_en"]
                    if headline
                    else "Symptoms require clinical assessment"
                )
            ),
            possible_condition_bn=(
                _GENERAL_CAUSE_BN
                if thin
                else (
                    headline["name_bn"]
                    if headline
                    else "উপসর্গগুলোর জন্য চিকিৎসকের মূল্যায়ন প্রয়োজন"
                )
            ),
            recommended_specialty=(
                recommended_specialty(
                    [item for item in conditions if severity == "SPECIALIST" or not item["is_red_flag"]],
                ) or _specialty_for(found)
            ),
            confidence=60,
            confidence_band=band,
            uncertainty_note=notes[0],
            uncertainty_note_bn=notes[1],
            low_confidence=low,
            matched_symptoms=[_readable(s) for s in found],
            reported_absent_symptoms=absent,
            safety_flags=[],
            differential=conditions,
            advice=(
                _SELF_CARE_NOTE_EN
                if not _needs_doctor(severity)
                else "Book a consultation with the recommended specialty."
            ),
            advice_bn=(
                _SELF_CARE_NOTE_BN
                if not _needs_doctor(severity)
                else "প্রস্তাবিত বিভাগের চিকিৎসকের সাথে পরামর্শের জন্য বুকিং দিন।"
            ),
            disclaimer=CLINICAL_DISCLAIMER,
            disclaimer_bn=CLINICAL_DISCLAIMER_BN,
            understanding=understanding,
            evidence_sources=retrieve_guidance_sources(
                symptoms=found, safety_flags=[],
                possible_condition=headline["name_en"] if headline else "",
            ),
            needs_doctor=_needs_doctor(severity),
            self_care_note=(
                "" if _needs_doctor(severity) else _SELF_CARE_NOTE_EN
            ),
            self_care_note_bn=(
                "" if _needs_doctor(severity) else _SELF_CARE_NOTE_BN
            ),
            is_underdetermined=thin,
        )

    # ---- Nothing recognised: safe fallback -------------------------------
    band, low, notes = _uncertainty(0, 0)
    return TriageResponse(
        triage_level=TriageLevel.TELECONSULT,
        possible_condition="Symptoms need clinical review",
        possible_condition_bn="উপসর্গগুলোর জন্য চিকিৎসকের পর্যালোচনা প্রয়োজন",
        recommended_specialty="General Physician",
        confidence=0,
        is_underdetermined=True,
        confidence_band=band,
        uncertainty_note=notes[0],
        uncertainty_note_bn=notes[1],
        low_confidence=low,
        matched_symptoms=[],
        reported_absent_symptoms=absent,
        safety_flags=[],
        advice="Book a consultation for a proper clinical assessment.",
        advice_bn="সঠিক মূল্যায়নের জন্য একজন চিকিৎসকের পরামর্শ নিন।",
        disclaimer=CLINICAL_DISCLAIMER,
        disclaimer_bn=CLINICAL_DISCLAIMER_BN,
        understanding=understanding,
        evidence_sources=retrieve_guidance_sources(
            symptoms=[], safety_flags=[], possible_condition="",
        ),
    )


def analyze_symptoms_service(symptoms: str) -> SymptomResponse:
    """Compatibility adapter for the original /symptom-checker endpoint."""
    result = triage_symptoms(TriageRequest(symptoms=symptoms))
    return SymptomResponse(
        severity=result.triage_level.value,
        possible_disease=result.possible_condition,
        recommended_specialist=result.recommended_specialty,
        confidence=result.confidence,
        recommendation=result.advice,
    )
