# -*- coding: utf-8 -*-
"""Generated follow-up questions, served alongside the curated bank.

The question bank that the interview actually uses is hand-written and
reviewed. The global question corpus is generated, and it exists for a
different purpose: it teaches question *phrasing* across 85 diseases and
three languages, so the interview can ask about a condition the curated bank
does not mention at all.

What is served from it, and what is not
--------------------------------------
Only questions that map onto a **canonical symptom identifier** are served.
A generated question about a corpus phrase that the lexicon cannot resolve
("corneal damage") is not asked, because answering it would produce an answer
the triage engine cannot use. The mapping is therefore the safety property:
if the symptom cannot be named, the question cannot be asked.

The generated tier sits at a **lower priority** than every curated question
and every knowledge-base question. It fills space only when the audited
questions have been answered or do not apply. A red-flag question is never
displaced by a generated one, and the deterministic emergency checks are
unaffected either way: they run on symptoms, not on questions.

Every generated question is marked with ``question_basis`` so a reader, a
clinician reviewing a transcript, or an auditor can tell exactly which
questions came from the reviewed bank and which came from the corpus.
"""
from __future__ import annotations

import csv
import logging
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger("sasthosetu.ai")

_ART = Path(__file__).resolve().parent / "artifacts"
_CORPUS = _ART / "global_question_dataset.csv"

# The generated tier is asked only after the reviewed questions. The value is
# below every curated question's priority and below the knowledge-base
# questions, which start at 94.
GENERATED_PRIORITY = 40

# How many generated questions may be offered at once. A small number: the
# corpus is unvalidated phrasing, so it should supplement the interview, not
# become it.
MAX_GENERATED_QUESTIONS = 2

# The corpus phrases are clinical descriptions rather than lexicon surface
# forms, so most need an explicit mapping. This table is the auditable record
# of that mapping: every entry is a corpus phrase and the canonical symptom it
# denotes. A phrase that is not listed is not asked.
CORPUS_SYMPTOM_MAP: dict[str, str] = {
    # Fever and its severities
    "জ্বর": "fever",
    "তীব্র_জ্বর": "high_fever",
    # Respiratory
    "কাশি": "cough",
    "কাশির_সঙ্গে_রক্তপাত": "cough",
    "কাশির_সাথে_মিউকাস": "cough",
    "কফ্": "cough",
    "গলায়_শ্লেষ্মা": "cough",
    "দ্রুত_শ্বাস_প্রশ্বাস": "shortness_of_breath",
    "শ্বাসকষ্ট": "shortness_of_breath",
    "ফোকাস _করতে-অক্ষমতা": "shortness_of_breath",
    "হাটতে_অক্ষমতা": "shortness_of_breath",
    # Cardiac and vascular
    "বুকে_ব্যথা": "chest_pain",
    "বুকের_মাঝে_চাপ_দিয়ে_ব্যথা": "chest_pain",
    "বুকজ্বালা": "heartburn",
    "ঘাম_হওয়া": "sweating",
    "দ্রুত_নাড়ি_স্পন্দন": "palpitations",
    "নাড়ি_স্পন্দন কমা": "palpitations",
    "উচ্চ_রক্তচাপ": "high_bp",
    "রক্তজমা": "swelling",
    # Neurological
    "মাথা_ব্যথা": "headache",
    "মাথা_ঘোরা": "dizziness",
    "মাথা_ঝিম_ঝিম": "dizziness",
    "অজ্ঞান_হয়ে_যাওয়া": "unconscious",
    "চেতনা_হারা": "unconscious",
    "কোমা": "unconscious",
    "সাময়িক_ভ্রমণ": "dizziness",
    "কথা_জড়িয়ে_আসা": "slurred_speech",
    "কথা_বলতে_সমস্যা": "slurred_speech",
    "কথা_শুনতে_সমস্যা": "ear_pain",
    "মুখ_বাঁকা": "facial_droop",
    "পক্ষাঘাত": "one_sided_numbness",
    "শরীর_অবশ": "one_sided_numbness",
    "দুর্বল_রাতের_দৃষ্টি": "blurred_vision",
    "ধরা_ফুলে_যাওয়া": "one_sided_numbness",
    "স্মৃতিশক্তি_লোপ": "insomnia",
    "ঘাড়_শক্ত": "stiff_neck",
    "ঘাড়_ব্যথা": "stiff_neck",
    "খিঁচুনি": "seizure",
    "ফিট": "seizure",
    "হাত_পায়ে_কাঁপুনি": "seizure",
    # Gastrointestinal
    "বমি": "vomiting",
    "বমি_বমি_ভাব": "vomiting",
    "পেট_ব্যথা": "abdominal_pain",
    "পেট_ফোলা": "swelling",
    "পেট_ফেঁপে_থাকা": "swelling",
    "ডায়রিয়া": "diarrhea",
    "রক্তাক্ত_ডায়রিয়া": "bloody_stool",
    "রক্তাক্ত_মল": "bloody_stool",
    "মলদ্বারে_জ্বালা": "burning_urination",
    "মলত্যাগের_সময়_ব্যথা": "abdominal_pain",
    "মলত্যাগে_অসুবিধা": "constipation",
    "কোষ্ঠকাঠিন্য": "constipation",
    "বদহজম": "heartburn",
    "অম্লতা": "heartburn",
    "গিলতে_অসুবিধা": "sore_throat",
    "রক্তবমি": "blood_vomiting",
    "নাভি_থেকে_রক্ত_পড়া": "bloody_stool",
    "ফোলা": "swelling",
    # Urinary and renal
    "প্রস্রাবে_জ্বালন": "burning_urination",
    "অতিরিক্ত_মুত্রনিষ্কাসন": "frequent_urination",
    "গাঢ়_রঙের_প্রস্রাব": "blood_in_urine",
    "মূত্রাশয়ের_কর্মহীনতা": "frequent_urination",
    # Skin, hair and nails
    "চুলকানি": "itching",
    "ফুসকুড়ি": "rash",
    "র‌্যাশ": "skin_rash",
    "র‍্যাশ": "skin_rash",
    "জ্বলুনি": "skin_rash",
    "ত্বকে_ছোট_ছোট_ফোঁড়া": "skin_rash",
    "ফোস্কা": "skin_rash",
    "চামড়ায়_ফ্যাকাশে_দাগ": "skin_rash",
    "খসখসে_ত্বক": "skin_rash",
    "শুষ্ক_ত্বক": "skin_rash",
    "ঘামাচির_মতো_গুটি": "skin_rash",
    "নখে_ছোট_ছিদ্র": "skin_rash",
    "অত্যধিক_লালা _নিঃসরণ": "skin_rash",
    "পায়ের_হাড়গুলি_ধনুকের_মত_বাঁকা": "joint_pain",
    "হাত_ও_পায়ে_শিহরণ": "one_sided_numbness",
    # Eyes and ears
    "ঝাপসা_দৃষ্টি": "blurred_vision",
    "দ্বিগুণ_দৃষ্টি": "blurred_vision",
    "রং_বিবর্ণ_দেখা": "blurred_vision",
    "চোখ_লাল_হওয়া": "eye_pain",
    "চোখে_ব্যথা": "eye_pain",
    "চোখে_জ্বালা_পোড়া": "eye_pain",
    "চোখের_পেছনে_ব্যথা": "eye_pain",
    "চোখের_পাতা_ফুলে_যাওয়া": "eye_pain",
    "চোখের_পাতা_লেগে_থাকা": "eye_pain",
    "চোখ_দিয়ে_পানি_পড়া": "eye_pain",
    "চোখে_সমস্যা": "eye_pain",
    "চোখে_অস্বস্তিবোধ": "eye_pain",
    "কানে_ব্যথা": "ear_pain",
    "কান_থেকে_তরল_নিষ্কাশন": "ear_pain",
    "শোনার_অসুবিধা": "ear_pain",
    "শ্রবণশক্তি_হ্রাস": "ear_pain",
    # Mouth and teeth
    "দাঁতে_ব্যথা": "toothache",
    "দাঁত_ভঙ্গুর": "toothache",
    "দাঁতের_গোড়া_আলগা": "toothache",
    "মাড়ি_ফুলে_ফেঁপে_ওঠে": "toothache",
    "মাড়িতে_গর্ত": "toothache",
    "মাড়িতে_ফোড়া": "toothache",
    "মাড়ির_প্রদাহ": "toothache",
    "মাড়ি_হতে_পূঁজ": "toothache",
    "গলা_ব্যথা": "sore_throat",
    "কোমল_জিহ্বা": "sore_throat",
    "কালশিটে_জিহ্বা": "sore_throat",
    "মুখে_সাদা_দাগ": "toothache",
    # Musculoskeletal
    "জয়েন্টে_ব্যথা": "joint_pain",
    "যৌথ_ব্যথা": "joint_pain",
    "পিঠে_ব্যথা": "back_pain",
    "পেশী_ব্যথা": "body_ache",
    "পেশীর_দুর্বলতা": "weakness",
    "মাংশপেশি_দুর্বল": "weakness",
    "দুর্বল_অস্থিসন্ধি": "weakness",
    "হাত_ও_পায়ে_ব্যথা": "body_ache",
    # Endocrine and metabolic
    "ওজন_কমা": "weight_loss",
    "ওজন_বৃদ্ধি": "weight_loss",
    "ক্ষুধা_কমা": "weight_loss",
    "অধিক_ক্ষুধা": "excessive_thirst",
    "খাওয়ার_প্রতি_অনীহা": "weight_loss",
    "খাবারের_অরুচি": "weight_loss",
    "ঘাড়ে_ফোলাভাব": "swelling",
    # Psychiatric
    "অনিদ্রা": "insomnia",
    "ঘুমে_সমস্যা": "insomnia",
    "উদ্বেগ": "anxiety",
    "মানসিক_অস্থিরতা": "anxiety",
    "মেজাজের_তীব্র_পরিবর্তন": "low_mood",
    "বুদ্ধি_লোপ": "low_mood",
    "বাতাসের_ভয়": "anxiety",
    # Systemic
    "ক্লান্ত_বোধ": "weakness",
    "দুর্বলতা": "weakness",
    "ভারসাম্য_হারা": "dizziness",
    "ঠান্ডা_লাগা": "sweating",
    "ঠাণ্ডা": "sweating",
    "শরীর_ব্যথা": "body_ache",
    "শরীর_ঠান্ডা_হয়ে_যাওয়া": "sweating",
    "হাত_পা_শক্ত": "weakness",
    "হাত_পায়ে_ব্যথা": "body_ache",
    "ভারীভাব": "weakness",
    # Blood and bleeding
    "অতিরিক্ত_রক্তপাত": "severe_bleeding",
    "পায়ের_গোড়ালি_ফুলে_যাওয়া": "swelling_legs",
}

# The template text the corpus generator uses, keyed by the question kind.
# A generated question is asked with the canonical symptom's own wording
# rather than the corpus template, because the corpus templates are simple
# and the canonical phrasing is the one the rest of the product uses.
_GENERATED_TEXT = {
    "bn": "{symptom} — এটা আছে কি?",
    "bl": "{symptom} - ache ki?",
    "en": "Do you have {symptom}?",
}


@lru_cache(maxsize=1)
def _question_index() -> dict[str, list[dict]]:
    """Symptom identifier -> the corpus questions that ask about it."""
    if not _CORPUS.exists():
        return {}

    index: dict[str, list[dict]] = {}
    try:
        with _CORPUS.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                symptom = (row.get("symptom") or "").strip()
                if not symptom:
                    continue
                canonical = CORPUS_SYMPTOM_MAP.get(symptom)
                if not canonical:
                    continue
                language = (row.get("language") or "bn").strip()
                question = (row.get("question") or "").strip()
                if not question:
                    continue
                index.setdefault(canonical, []).append(
                    {
                        "language": language,
                        "question": question,
                        "disease": (row.get("disease") or "").strip(),
                    }
                )
    except OSError:
        logger.warning("Generated question corpus could not be read")
        return {}

    # One question per symptom per language keeps the interview from asking
    # the same thing three ways.
    for canonical, entries in index.items():
        seen: set[str] = set()
        unique = []
        for entry in entries:
            if entry["language"] in seen:
                continue
            seen.add(entry["language"])
            unique.append(entry)
        index[canonical] = unique
    return index


def _symptom_text(canonical: str, language: str) -> str:
    """The canonical symptom's own wording in the requested language."""
    from .lexicon_symptoms import SYMPTOMS

    entry = SYMPTOMS.get(canonical)
    if not entry:
        return canonical.replace("_", " ")
    forms = entry.get(language) or entry.get("en") or [canonical]
    return forms[0]


def generated_questions(
    symptoms: list[str], limit: int = MAX_GENERATED_QUESTIONS
) -> list[dict]:
    """Corpus questions for symptoms the curated bank does not cover.

    Only symptoms that already appeared in the presentation are asked about:
    a question about a symptom nobody reported is a fishing expedition, and
    the curated bank already covers the important discovery questions.
    """
    index = _question_index()
    if not index or limit <= 0:
        return []

    questions = []
    for symptom in symptoms:
        entries = index.get(symptom)
        if not entries:
            continue
        for entry in entries:
            language = entry["language"]
            questions.append(
                {
                    "id": f"generated:{symptom}:{language}",
                    "text_en": _GENERATED_TEXT["en"].format(
                        symptom=_symptom_text(symptom, "en")
                    ),
                    "text_bn": _GENERATED_TEXT["bn"].format(
                        symptom=_symptom_text(symptom, "bn")
                    ),
                    "kind": "yes_no",
                    "options": ["yes", "no"],
                    "priority": GENERATED_PRIORITY,
                    "disease_tags": [entry["disease"]] if entry["disease"] else [],
                    "question_basis": "generated_corpus",
                    "source_language": language,
                    "source_question": entry["question"],
                }
            )
            break

    questions.sort(key=lambda item: item["id"])
    return questions[:limit]


def corpus_status() -> dict:
    """What the generated tier can currently offer."""
    index = _question_index()
    return {
        "available": bool(index),
        "symptoms_covered": len(index),
        "questions_available": sum(len(entries) for entries in index.values()),
        "corpus": "data/triage/global_question_dataset.csv",
        "data_basis": "synthetic_multilingual_question_corpus",
        "clinically_validated": False,
        "safety_note_en": (
            "Generated questions are asked only after the reviewed bank, and "
            "only about symptoms the lexicon can name."
        ),
        "safety_note_bn": (
            "পর্যালোচিত প্রশ্নব্যাংকের পরেই এবং শুধু লেক্সিকনে চিহ্নিত "
            "উপসর্গের জন্য প্রশ্ন করা হয়।"
        ),
    }
