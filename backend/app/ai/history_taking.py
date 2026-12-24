# -*- coding: utf-8 -*-
"""Doctor-style history taking: core questions and complaint templates.

A clinician who hears "my chest hurts" does not ask one question and stop.
They take a short, ordered history: danger signs first, then who the
patient is (age, and sex or pregnancy when it matters), then the standard
points about the complaint itself (where, what it feels like, does it
spread, what makes it worse, what comes with it), then how bad it is and
which way it is going, then relevant background.

This module holds that history as reviewed data. It does not choose the
next question on its own: ``follow_up.next_questions`` merges these
candidates with the existing safety questions and enforces the cap. The
wording is plain, Bangla first, and written for a patient rather than a
clinician. It has not yet been reviewed by a Bangla-speaking clinician;
see ``docs/adaptive_symptom_interview.md``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .lexicon import SYMPTOMS
from .questions import YES_NO, Question
from .safety import check_red_flags

MAX_HISTORY_QUESTIONS = 8
# Every question at or above this priority is a safety question. Safety
# questions are asked first and are never removed by the cap.
SAFETY_PRIORITY = 112
_TEMPLATE_TOP = 107
_TEMPLATE_FLOOR = 90
_RED_FLAG_QUESTION_PRIORITY = 113
# The first three history questions are the complaint's essential points.
# Severity and course come straight after them, before the remaining
# template questions, so the cap never cuts the answers that can raise the
# level ("severe", "getting worse").
_ESSENTIAL_SLOTS = 3
_AFTER_SEVERITY_TOP = 102
# Template questions whose "yes" is an emergency on its own. They are danger
# questions, so they are asked first and the cap never removes them.
_DANGER_QUESTIONS = {"hx:msk:numbness", "hx:eye:sudden_loss", "hx:preg:movement"}


def _options(*rows: tuple[str, str, str]) -> tuple[dict[str, str], ...]:
    return tuple({"value": value, "label_en": en, "label_bn": bn} for value, en, bn in rows)


def _yes_no(key: str, en: str, bn: str) -> Question:
    return Question(key, en, bn, options=YES_NO)


_NOT_SURE = ("unknown", "Not sure", "নিশ্চিত নই")


def _choice(key: str, en: str, bn: str, *rows: tuple[str, str, str]) -> Question:
    # Every choice can be skipped, as a patient can at a real consultation.
    if not any(row[0] == "unknown" for row in rows):
        rows = (*rows, _NOT_SURE)
    return Question(key, en, bn, options=_options(*rows))


CORE: dict[str, Question] = {
    "age": Question("age", "How old is the patient (in years)?", "রোগীর বয়স কত (বছর)?", "number", priority=111),
    "sex": _choice(
        "sex", "Is the patient female or male?", "রোগী নারী না পুরুষ?",
        ("female", "Female", "নারী"), ("male", "Male", "পুরুষ"), ("unknown", "Prefer not to say", "বলতে চাই না"),
    ),
    "pregnant": _yes_no(
        "pregnant", "Could you be pregnant, or has your period been missed?",
        "আপনি কি গর্ভবতী হতে পারেন, বা মাসিক বন্ধ আছে?",
    ),
    "severity": _choice(
        "severity", "How bad is it right now?", "এখন কষ্টটা কতটা বেশি?",
        ("mild", "Mild — I can do my usual work", "হালকা — স্বাভাবিক কাজ করতে পারছি"),
        ("moderate", "Moderate — it gets in the way", "মাঝারি — কাজে অসুবিধা হচ্ছে"),
        ("severe", "Severe — I cannot do my usual work", "তীব্র — স্বাভাবিক কাজ করতে পারছি না"),
    ),
    "course": _choice(
        "course", "Since it started, is it getting better, staying the same or getting worse?",
        "শুরু হওয়ার পর থেকে এটা কি কমছে, একই আছে, নাকি বাড়ছে?",
        ("better", "Getting better", "কমছে"), ("same", "About the same", "একই রকম"), ("worse", "Getting worse", "বাড়ছে"),
    ),
    "chronic_conditions": _choice(
        "chronic_conditions", "Do you have a long-term illness?", "আপনার কি দীর্ঘমেয়াদি কোনো রোগ আছে?",
        ("none", "None", "নেই"), ("diabetes", "Diabetes", "ডায়াবেটিস"),
        ("high_bp", "High blood pressure", "উচ্চ রক্তচাপ"), ("heart", "Heart disease", "হৃদরোগ"),
        ("lung", "Asthma or lung disease", "হাঁপানি বা ফুসফুসের রোগ"), ("kidney", "Kidney disease", "কিডনির রোগ"),
        ("several", "More than one of these", "একাধিক"),
    ),
    "medicines": Question(
        "medicines", "Are you taking any regular medicines? Write their names, or write 'none'.",
        "নিয়মিত কোনো ওষুধ খান? নাম লিখুন, না খেলে লিখুন 'না'।", "free_text",
    ),
}
_CORE_PRIORITY = {"age": 111, "sex": 109, "pregnant": 108, "severity": 104, "course": 103,
                  "chronic_conditions": 61, "medicines": 60}


def _symptom(key: str, en: str, bn: str) -> Question:
    if key not in SYMPTOMS:
        raise ValueError(f"Unknown symptom in a history template: {key}")
    return _yes_no(f"symptom:{key}", en, bn)


@dataclass(frozen=True)
class Template:
    complaint: str
    triggers: frozenset[str]
    questions: tuple[Question, ...]
    sex_relevant: bool = False

    @property
    def essential(self) -> tuple[str, ...]:
        return tuple(question.id for question in self.questions[:3])


_T = Template
TEMPLATES: dict[str, Template] = {t.complaint: t for t in (
    _T("fever", frozenset({"fever", "high_fever"}), (
        _choice("hx:fever:measured", "If you measured it, how high was the temperature?",
                "থার্মোমিটারে মাপলে জ্বর কত ছিল?",
                ("below_100", "Below 100°F", "১০০°F এর কম"), ("100_102", "100–102°F", "১০০–১০২°F"),
                ("above_102", "Above 102°F", "১০২°F এর বেশি"), ("not_measured", "Not measured", "মাপা হয়নি")),
        _yes_no("hx:fever:chills", "Do you shiver or feel very cold when the fever comes?",
                "জ্বর আসার সময় কি কাঁপুনি দেয় বা খুব শীত লাগে?"),
        _choice("hx:fever:pattern", "Is the fever there all the time, or does it come and go?",
                "জ্বর কি সবসময় থাকে, নাকি আসে-যায়?",
                ("constant", "All the time", "সবসময়"), ("comes_and_goes", "Comes and goes", "আসে-যায়"),
                ("night_only", "Mostly at night", "বেশিরভাগ রাতে")),
        _symptom("body_ache", "Do you have body or muscle aches?", "শরীরে বা মাংসপেশিতে ব্যথা আছে কি?"),
    )),
    _T("headache", frozenset({"headache"}), (
        _choice("hx:headache:site", "Where is the headache?", "মাথার কোথায় ব্যথা?",
                ("one_side", "One side", "এক পাশে"), ("both_sides", "Both sides", "দুই পাশে"),
                ("forehead", "Forehead", "কপালে"), ("back_of_head", "Back of the head", "মাথার পেছনে")),
        _choice("hx:headache:character", "What does the headache feel like?", "ব্যথাটা কেমন লাগে?",
                ("throbbing", "Throbbing, pulsing", "দপদপ করে"), ("pressing", "Pressing, tight band", "চেপে ধরার মতো"),
                ("sharp", "Sharp, stabbing", "তীক্ষ্ণ, খোঁচা দেওয়ার মতো")),
        _symptom("stiff_neck", "Is your neck stiff, so that bending your chin to your chest hurts?",
                 "ঘাড় কি শক্ত হয়ে গেছে, থুতনি বুকে লাগাতে ব্যথা লাগে?"),
        _symptom("blurred_vision", "Is your vision blurred or changed?", "চোখে কি ঝাপসা দেখছেন বা দৃষ্টি বদলেছে?"),
        _symptom("vomiting", "Have you vomited with the headache?", "মাথাব্যথার সঙ্গে বমি হয়েছে কি?"),
    ), sex_relevant=True),
    _T("chest_pain", frozenset({"chest_pain"}), (
        _choice("hx:chest:site", "Where in the chest is the pain?", "বুকের কোথায় ব্যথা?",
                ("centre", "Centre of the chest", "বুকের মাঝখানে"), ("left", "Left side", "বাম দিকে"),
                ("right", "Right side", "ডান দিকে"), ("all_over", "All over", "পুরো বুকে")),
        _choice("hx:chest:character", "What does the pain feel like?", "ব্যথাটা কেমন লাগে?",
                ("pressure", "Pressure, squeezing or heaviness", "চাপ, চেপে ধরা বা ভারী লাগা"),
                ("sharp", "Sharp, worse when breathing in", "তীক্ষ্ণ, শ্বাস নিলে বাড়ে"),
                ("burning", "Burning", "জ্বালাপোড়া")),
        _yes_no("hx:chest:radiation", "Does the pain spread to your arm, jaw, neck or back?",
                "ব্যথা কি হাত, চোয়াল, ঘাড় বা পিঠে ছড়িয়ে যায়?"),
        _yes_no("hx:chest:exertion", "Does it get worse when you walk or climb stairs?",
                "হাঁটলে বা সিঁড়ি উঠলে কি ব্যথা বাড়ে?"),
        _symptom("sweating", "Are you sweating heavily with the pain?", "ব্যথার সঙ্গে কি খুব ঘাম হচ্ছে?"),
    )),
    _T("abdominal_pain", frozenset({"abdominal_pain"}), (
        _choice("hx:abdomen:site", "Where in the belly is the pain?", "পেটের কোথায় ব্যথা?",
                ("upper", "Upper belly", "পেটের উপরের দিকে"), ("around_navel", "Around the navel", "নাভির চারপাশে"),
                ("lower_right", "Lower right", "নিচে ডান দিকে"), ("lower_left", "Lower left", "নিচে বাম দিকে"),
                ("lower_middle", "Lower middle", "তলপেটের মাঝখানে"), ("all_over", "All over", "পুরো পেটে")),
        _choice("hx:abdomen:pattern", "Is the pain constant, or does it come in waves?",
                "ব্যথা কি একটানা থাকে, নাকি ঢেউয়ের মতো আসে-যায়?",
                ("constant", "Constant", "একটানা"), ("comes_and_goes", "Comes and goes", "আসে-যায়"),
                ("cramping", "Cramping, twisting", "মোচড় দেওয়ার মতো")),
        _symptom("vomiting", "Have you vomited?", "বমি হয়েছে কি?"),
        _symptom("diarrhea", "Do you have loose or watery stools?", "পাতলা পায়খানা হচ্ছে কি?"),
    ), sex_relevant=True),
    _T("cough", frozenset({"cough"}), (
        _choice("hx:cough:sputum", "Is the cough dry, or does it bring up phlegm?", "কাশি কি শুকনো, নাকি কফ ওঠে?",
                ("dry", "Dry", "শুকনো"), ("phlegm", "With phlegm", "কফসহ"), ("blood", "With blood", "রক্তসহ")),
        _symptom("fever", "Do you have a fever?", "জ্বর আছে কি?"),
        _symptom("night_sweats", "Do you sweat heavily at night?", "রাতে কি খুব ঘাম হয়?"),
        _symptom("weight_loss", "Have you lost weight without trying?", "চেষ্টা ছাড়াই কি ওজন কমে গেছে?"),
    )),
    _T("breathing", frozenset({"shortness_of_breath"}), (
        _choice("hx:breath:onset", "Did the breathing trouble start suddenly or slowly?",
                "শ্বাসকষ্ট কি হঠাৎ শুরু হয়েছে, নাকি ধীরে ধীরে?",
                ("sudden", "Suddenly", "হঠাৎ"), ("gradual", "Slowly", "ধীরে ধীরে")),
        _yes_no("hx:breath:exertion_only", "Does it happen only when you walk or work?",
                "শুধু হাঁটলে বা কাজ করলে কি হয়?"),
        _symptom("chest_pain", "Do you have chest pain?", "বুকে ব্যথা আছে কি?"),
        _symptom("swelling_legs", "Are your legs or ankles swollen?", "পা বা গোড়ালি ফুলে গেছে কি?"),
    )),
    _T("gut", frozenset({"diarrhea", "vomiting"}), (
        _choice("hx:gut:frequency", "How many times a day is it happening?", "দিনে কতবার হচ্ছে?",
                ("under_3", "Fewer than 3", "৩ বারের কম"), ("3_to_5", "3 to 5 times", "৩ থেকে ৫ বার"),
                ("6_plus", "6 or more", "৬ বা তার বেশি")),
        _yes_no("hx:gut:shared_food", "Did others who ate the same food become ill too?",
                "একই খাবার খেয়ে অন্য কেউ কি অসুস্থ হয়েছে?"),
        _symptom("abdominal_pain", "Do you have belly pain?", "পেটে ব্যথা আছে কি?"),
        _symptom("fever", "Do you have a fever?", "জ্বর আছে কি?"),
    )),
    _T("urinary", frozenset({"burning_urination", "frequent_urination", "blood_in_urine"}), (
        # Fever and side pain come early: together with burning they are
        # what separates a kidney infection from a bladder infection.
        _symptom("burning_urination", "Does it burn or hurt when you pass urine?", "প্রস্রাবের সময় জ্বালা বা ব্যথা করে কি?"),
        _symptom("fever", "Do you have a fever or shivering?", "জ্বর বা কাঁপুনি আছে কি?"),
        _yes_no("hx:urine:flank", "Do you have pain in your side or back, just below the ribs?",
                "কোমরের পাশে বা পিঠে, পাঁজরের ঠিক নিচে ব্যথা আছে কি?"),
        _symptom("frequent_urination", "Do you need to pass urine much more often than usual?",
                 "স্বাভাবিকের চেয়ে অনেক ঘন ঘন প্রস্রাব হচ্ছে কি?"),
        _symptom("blood_in_urine", "Have you seen blood in your urine?", "প্রস্রাবে রক্ত দেখেছেন কি?"),
    ), sex_relevant=True),
    _T("musculoskeletal", frozenset({"back_pain", "joint_pain"}), (
        _yes_no("hx:msk:injury", "Did it start after a fall, injury or lifting something heavy?",
                "পড়ে যাওয়া, আঘাত বা ভারী কিছু তোলার পর কি শুরু হয়েছে?"),
        _yes_no("hx:msk:radiation", "Does the pain shoot down your leg or arm?",
                "ব্যথা কি পা বা হাত বেয়ে নিচে নামে?"),
        _symptom("swelling", "Is the painful area swollen?", "ব্যথার জায়গাটা কি ফুলে গেছে?"),
        _yes_no("hx:msk:night", "Is the pain worse at night or when resting?", "রাতে বা বিশ্রামে কি ব্যথা বেশি হয়?"),
        _yes_no("hx:msk:numbness", "Do you have numbness or weakness in your legs, or trouble controlling urine or stool?",
                "পায়ে অবশ ভাব বা দুর্বলতা, বা প্রস্রাব-পায়খানা ধরে রাখতে সমস্যা আছে কি?"),
    )),
    _T("skin", frozenset({"rash", "skin_rash", "itching"}), (
        _yes_no("hx:skin:spreading", "Is the rash spreading?", "র‍্যাশ কি ছড়িয়ে পড়ছে?"),
        _yes_no("hx:skin:new_medicine", "Did it start after a new medicine, food or cream?",
                "নতুন কোনো ওষুধ, খাবার বা ক্রিম ব্যবহারের পর কি শুরু হয়েছে?"),
        _yes_no("hx:skin:mucosa", "Are there blisters or sores in your mouth, eyes or private parts?",
                "মুখে, চোখে বা গোপনাঙ্গে ফোস্কা বা ঘা আছে কি?"),
        _symptom("fever", "Do you have a fever?", "জ্বর আছে কি?"),
    )),
    _T("dizziness", frozenset({"dizziness"}), (
        _choice("hx:dizzy:type", "What kind of dizziness is it?", "মাথা ঘোরা কেমন?",
                ("spinning", "The room spins", "চারপাশ ঘুরছে মনে হয়"),
                ("light_headed", "Light-headed, about to faint", "মাথা হালকা, অজ্ঞান হয়ে যাব মনে হয়"),
                ("unsteady", "Unsteady when walking", "হাঁটতে গেলে টলমল লাগে")),
        _yes_no("hx:dizzy:fainted", "Have you fainted?", "অজ্ঞান হয়ে গিয়েছিলেন কি?"),
        _symptom("palpitations", "Do you feel your heart racing or pounding?", "বুক ধড়ফড় করে কি?"),
        _symptom("one_sided_numbness", "Is one side of your face, arm or leg numb or weak?",
                 "মুখ, হাত বা পায়ের এক পাশ কি অবশ বা দুর্বল লাগছে?"),
    ), sex_relevant=True),
    _T("sore_throat", frozenset({"sore_throat"}), (
        _yes_no("hx:throat:saliva", "Is it so painful that you cannot swallow your own saliva?",
                "এত ব্যথা যে নিজের থুথুও গিলতে পারছেন না?"),
        _yes_no("hx:throat:white_patches", "Are there white patches at the back of your throat?",
                "গলার ভেতরে কি সাদা দাগ দেখা যায়?"),
        _symptom("fever", "Do you have a fever?", "জ্বর আছে কি?"),
        _symptom("cough", "Do you have a cough?", "কাশি আছে কি?"),
    )),
    _T("eye", frozenset({"eye_pain", "blurred_vision"}), (
        _yes_no("hx:eye:red", "Is the eye red?", "চোখ কি লাল হয়ে আছে?"),
        _yes_no("hx:eye:injury", "Did something hit the eye, or did a chemical get into it?",
                "চোখে কি কিছু লেগেছে, বা কোনো রাসায়নিক পড়েছে?"),
        _yes_no("hx:eye:sudden_loss", "Did you suddenly lose part or all of your vision?",
                "হঠাৎ কি আংশিক বা পুরো দৃষ্টি চলে গেছে?"),
        _symptom("headache", "Do you have a headache too?", "সঙ্গে মাথাব্যথা আছে কি?"),
    )),
    _T("fatigue", frozenset({"weakness", "fatigue"}), (
        _symptom("weight_loss", "Have you lost weight without trying?", "চেষ্টা ছাড়াই কি ওজন কমে গেছে?"),
        _symptom("excessive_thirst", "Are you very thirsty all the time?", "সবসময় কি খুব পিপাসা লাগে?"),
        _symptom("frequent_urination", "Are you passing urine much more often?", "অনেক ঘন ঘন প্রস্রাব হচ্ছে কি?"),
        _yes_no("hx:fatigue:blood_loss", "Have you had heavy periods or black, tarry stools?",
                "মাসিকে অনেক বেশি রক্ত যায়, বা পায়খানা কালো আলকাতরার মতো হয়েছে কি?"),
        _symptom("low_mood", "Have you been feeling low or lost interest in things?",
                 "মন খারাপ থাকে বা কোনো কিছুতে আগ্রহ পাচ্ছেন না?"),
    ), sex_relevant=True),
    _T("pregnancy", frozenset({"missed_period", "pregnancy_bleeding", "pregnancy_pain"}), (
        Question("hx:preg:months", "How many months pregnant are you?", "কত মাসের গর্ভবতী?", "number"),
        _yes_no("hx:preg:movement", "If you are past five months, has the baby been moving less than usual?",
                "পাঁচ মাস পার হলে, বাচ্চার নড়াচড়া কি স্বাভাবিকের চেয়ে কমে গেছে?"),
        _symptom("headache", "Do you have a severe headache?", "তীব্র মাথাব্যথা আছে কি?"),
        _symptom("blurred_vision", "Is your vision blurred?", "চোখে ঝাপসা দেখছেন কি?"),
        _symptom("swelling_legs", "Are your face, hands or feet swollen?", "মুখ, হাত বা পা ফুলে গেছে কি?"),
    )),
)}
_CONTEXT_TEMPLATES = {"chest_pain", "breathing", "dizziness", "fatigue"}
_PREGNANCY_SYMPTOMS = {"missed_period", "pregnancy_bleeding", "pregnancy_pain"}
_PREGNANT_WORDS = re.compile(r"গর্ভবতী|গর্ভাবস্থা|অন্তঃসত্ত্বা|pregnan|pet e baccha|pete baccha|garbhabati|gorbhoboti")


def _priority(question: Question, slot: int | None) -> Question:
    symptom = question.id.removeprefix("symptom:")
    if question.id in _DANGER_QUESTIONS or (question.id.startswith("symptom:") and check_red_flags([symptom])):
        return replace(question, priority=_RED_FLAG_QUESTION_PRIORITY)
    if slot is None:
        return replace(question, priority=_CORE_PRIORITY[question.id])
    if slot < _ESSENTIAL_SLOTS:
        return replace(question, priority=_TEMPLATE_TOP - slot)
    return replace(question, priority=max(_TEMPLATE_FLOOR, _AFTER_SEVERITY_TOP - (slot - _ESSENTIAL_SLOTS)))


REGISTRY: dict[str, Question] = {key: _priority(question, None) for key, question in CORE.items()}
for _template in TEMPLATES.values():
    for _position, _question in enumerate(_template.questions):
        REGISTRY.setdefault(_question.id, _priority(_question, _position))

# Questions about periods or pregnancy. Whatever chose them (a template, the
# smart chooser, the learned ranker), they are never put to a man, and never
# to a girl or woman outside the childbearing years.
WOMEN_ONLY = frozenset({
    "pregnant", "hx:preg:months", "hx:preg:movement",
    *(f"symptom:{name}" for name in _PREGNANCY_SYMPTOMS),
})
_CHILDBEARING_AGES = (12, 50)


def applies_to_patient(key: str, sex: str | None, age: int | None) -> bool:
    """Whether a question can be asked of this patient at all."""
    if key not in WOMEN_ONLY:
        return True
    if sex == "male":
        return False
    if age is not None and not _CHILDBEARING_AGES[0] <= age <= _CHILDBEARING_AGES[1]:
        return False
    # Pregnancy itself is asked only once the patient said she is a woman.
    return key != "pregnant" or sex == "female"


# The weakness check asks about blood loss. Heavy periods are one cause, but
# only for a woman: a man is asked about the other kinds of bleeding.
_BLOOD_LOSS_WORDING = {
    "female": (
        "Have you had heavy periods or black, tarry stools?",
        "মাসিকে অনেক বেশি রক্ত যায়, বা পায়খানা কালো আলকাতরার মতো হয়েছে কি?",
    ),
    # Only slow blood loss belongs here: a "yes" means a doctor today. Blood
    # in vomit or from the gums with fever is an emergency, asked among the
    # danger checks, so it is never folded into this question.
    "male": (
        "Have you had black, tarry stools, or lost a lot of blood recently?",
        "পায়খানা কালো আলকাতরার মতো হয়েছে, বা সম্প্রতি শরীর থেকে অনেক রক্ত গেছে কি?",
    ),
    None: (
        "Have you had black, tarry stools, lost a lot of blood recently, or (for women) very heavy periods?",
        "পায়খানা কালো আলকাতরার মতো, সম্প্রতি অনেক রক্ত যাওয়া, বা (নারীদের) মাসিকে অনেক বেশি রক্ত গেছে কি?",
    ),
}


_NFC = __import__("unicodedata").normalize
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def _pattern(*alternatives: str) -> re.Pattern:
    return re.compile("|".join(_NFC("NFC", item) for item in alternatives), re.IGNORECASE)


_CHILLS = _pattern(r"কাঁপুনি", r"কাপুনি", r"কাঁপিয়ে", r"শীত করে", r"শীত শীত", r"\bkap(?:u|o)ni\b", r"\bkapiye\b",
                   r"\bshe?e?t kore\b", r"\bchills?\b", r"\bshiver(?:ing|s)?\b", r"\brigou?rs?\b")
_NO_CHILLS = _pattern(r"(?:কাঁপুনি|কাপুনি)\s*(?:নেই|নাই|নেই|হয় না|দেয় না)", r"\bkap(?:u|o)ni\s*(?:nai|nei|nay|hoy na|dey na)\b",
                      r"\bno\s+(?:chills?|shivering)\b", r"\bwithout\s+(?:chills?|shivering)\b",
                      r"\bnot\s+shivering\b")
_COMES_AND_GOES = _pattern(r"আসে\s*(?:আর\s*|-\s*)?যায়", r"থেমে থেমে জ্বর", r"\ba(?:s|sh)e\s*(?:ar\s*)?ja(?:y|i)\b",
                           r"\btheme theme\b", r"\bcomes? and goes?\b", r"\bon and off\b", r"\boff and on\b",
                           r"\bintermittent\b")
_CONSTANT = _pattern(r"সবসময় জ্বর", r"সারাক্ষণ জ্বর", r"জ্বর সবসময়", r"\bsob ?shomoy jor\b", r"\bjor sob ?shomoy\b",
                     r"\ball the time\b", r"\bconstant fever\b", r"\bcontinuous fever\b", r"\bfever (?:is )?constant\b")
_FEVER_WORDS = _pattern(r"জ্বর", r"\bj(?:w|o)ou?r\b", r"\bjor\b", r"\bfever", r"\bfebrile\b", r"\bpyrexia\b", r"\btemperature\b")
_STOOL_COUNT = _pattern(r"(\d{1,2})\s*(?:বার|bar|baar|times?|x)\b")
_STOOL_WORDS = _pattern(r"পায়খানা", r"পাতলা", r"\bpaykhana\b", r"\bpatla\b", r"\bdiarr?h?o?ea\b", r"\bloose\b",
                        r"\bstools?\b", r"\bmotions?\b", r"\bdaira\b")


def note_answers(note: str) -> dict[str, str]:
    """History answers the patient already gave in their own words.

    Only what is said plainly is read: "many times" is not a number of
    stools, so that question is still asked. A question answered here is
    neither asked again nor counted as one of the interview's questions.
    """
    text = _NFC("NFC", note or "").translate(_BN_DIGITS)
    answers: dict[str, str] = {}
    if _FEVER_WORDS.search(text) or _CHILLS.search(text):
        if _NO_CHILLS.search(text):
            answers["hx:fever:chills"] = "no"
        elif _CHILLS.search(text):
            answers["hx:fever:chills"] = "yes"
    if _FEVER_WORDS.search(text):
        if _COMES_AND_GOES.search(text):
            answers["hx:fever:pattern"] = "comes_and_goes"
        elif _CONSTANT.search(text):
            answers["hx:fever:pattern"] = "constant"
    if _STOOL_WORDS.search(text):
        count = _STOOL_COUNT.search(text)
        if count:
            times = int(count.group(1))
            answers["hx:gut:frequency"] = "under_3" if times < 3 else ("3_to_5" if times <= 5 else "6_plus")
    return {key: value for key, value in answers.items() if key in REGISTRY}


def worded_for_patient(question: Question, sex: str | None) -> Question:
    """The question in the wording that fits this patient's sex."""
    if question.id != "hx:fatigue:blood_loss":
        return question
    en, bn = _BLOOD_LOSS_WORDING.get(sex, _BLOOD_LOSS_WORDING[None])
    return replace(question, text_en=en, text_bn=bn)


def active_templates(symptoms: set[str], presenting: set[str] | None = None) -> list[Template]:
    """Templates for the reported complaints, the most acute first.

    The patient's own complaint (``presenting``, from the note) comes before
    a template that an interview answer opened: a "yes" to fever during a
    urinary history adds the fever points after the urinary ones.
    """
    presenting = symptoms if presenting is None else presenting
    matched = [template for template in TEMPLATES.values() if template.triggers & symptoms]
    return sorted(matched, key=lambda t: (
        not t.triggers & presenting,
        -max(SYMPTOMS[s]["level"] for s in t.triggers & symptoms),
        t.complaint,
    ))


def pregnancy_known(symptoms: set[str], note: str) -> bool:
    """Whether the note already settles pregnancy, either way ("pregnant" or "not pregnant")."""
    return bool(symptoms & _PREGNANCY_SYMPTOMS) or bool(_PREGNANT_WORDS.search(note.lower()))


_DENIED_BEFORE = re.compile(r"(?:\bnot|\bno|\bnever|\bisn't|\baren't)\s*$")
_DENIED_AFTER = re.compile(r"^\S*\s*(?:না|নই|নয়|নাই|na|noi|nai|not)(?=\W|$)")


def pregnancy_stated(note: str) -> bool:
    """Whether the note says the patient is pregnant ("ami pregnant"), not that she is not."""
    text = (note or "").lower()
    for match in _PREGNANT_WORDS.finditer(text):
        before = text[max(0, match.start() - 12):match.start()]
        after = text[match.end():match.end() + 16]
        if not _DENIED_BEFORE.search(before) and not _DENIED_AFTER.match(after):
            return True
    return False


def _completes_danger(key: str, symptoms: set[str], age: int | None) -> bool:
    """A symptom question whose "yes" would complete a red-flag combination."""
    if not key.startswith("symptom:"):
        return False
    before = {flag["flag"] for flag in check_red_flags(symptoms, age)}
    after = {flag["flag"] for flag in check_red_flags(symptoms | {key.removeprefix("symptom:")}, age)}
    return bool(after - before)


def _danger_by_answer(key: str, answers: dict[str, str]) -> bool:
    """A question that decides an emergency given an earlier answer."""
    return key == "hx:chest:radiation" and answers.get("hx:chest:character") == "pressure"


def promoted_to_danger(key: str, symptoms: set[str], answers: dict[str, str], age: int | None) -> bool:
    """Whether a history question is asked as a danger question in this encounter."""
    others = symptoms - {key.removeprefix("symptom:")}
    return _completes_danger(key, others, age) or _danger_by_answer(key, answers)


def history_candidates(
    symptoms: set[str], known: set[str], answers: dict[str, str],
    age: int | None, sex: str | None, pregnant_known: bool,
    presenting: set[str] | None = None, pregnant: bool = False,
) -> list[Question]:
    """Applicable, unanswered history questions, in clinical order."""
    if not symptoms:
        return []
    templates = active_templates(symptoms, presenting)
    sex = sex or answers.get("sex")
    sex_relevant = any(t.sex_relevant for t in templates)
    asked: list[Question] = []

    def offer(question: Question) -> None:
        if question.id in answers or any(q.id == question.id for q in asked):
            return
        if question.id.startswith("symptom:") and question.id.removeprefix("symptom:") in known:
            return
        asked.append(question)

    if age is None:
        offer(REGISTRY["age"])
    # Sex only decides whether pregnancy is asked, so it is asked only then.
    childbearing = age is None or 12 <= age <= 50
    if sex_relevant and not sex and not pregnant_known and childbearing:
        offer(REGISTRY["sex"])
    if (sex_relevant and sex == "female" and not pregnant_known
            and (age is None or 12 <= age <= 50)):
        offer(REGISTRY["pregnant"])
    slot = 0
    for template in templates:
        for question in template.questions:
            # A point the note already answered ("burning urination") does
            # not take one of the essential slots, so the next point moves up.
            told = (question.id not in answers and question.id.startswith("symptom:")
                    and question.id.removeprefix("symptom:") in known)
            repeated = question.id not in answers and any(q.id == question.id for q in asked)
            if question.id in REGISTRY and REGISTRY[question.id].priority >= SAFETY_PRIORITY:
                offer(REGISTRY[question.id])
            elif _completes_danger(question.id, symptoms, age) or _danger_by_answer(question.id, answers):
                offer(replace(question, priority=_RED_FLAG_QUESTION_PRIORITY))
            else:
                offer(_priority(question, slot))
            if not told and not repeated:
                slot += 1
    offer(REGISTRY["severity"])
    offer(REGISTRY["course"])
    if ((age is not None and age >= 40) or answers.get("pregnant") == "yes" or pregnant
            or any(t.complaint in _CONTEXT_TEMPLATES for t in templates)):
        offer(REGISTRY["chronic_conditions"])
        offer(REGISTRY["medicines"])
    return asked


_BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_MONTH_WORDS = re.compile(r"মাস|mash|mas\b|month")
_YEAR_WORDS = re.compile(r"বছর|বয়স|bochor|bosor|boyos|year|yr")


def parse_age(answer: str) -> int | None:
    """Read an age answer such as "35", "৩৫", "35 bochor" or "6 mash" (an infant)."""
    text = (answer or "").translate(_BANGLA_DIGITS).lower()
    match = re.search(r"\d{1,3}", text)
    if not match or re.search(r"-\s*\d", text):
        return None
    value = int(match.group())
    # "6 mash" is an infant; "35 years 6 months" is 35.
    if _MONTH_WORDS.search(text) and not _YEAR_WORDS.search(text):
        value //= 12
    return value if 0 <= value <= 120 else None


def interview_age(age_years: int | None, extracted, answers: dict[str, str]) -> int | None:
    """Form age first, then an age in the note, then the interview answer."""
    if age_years is not None:
        return age_years
    if extracted.age is not None:
        return extracted.age
    return parse_age(answers.get("age", ""))


def is_safety_question(key: str) -> bool:
    question = REGISTRY.get(key)
    if question is not None:
        return question.priority >= SAFETY_PRIORITY
    return key.startswith("symptom:") and bool(check_red_flags([key.removeprefix("symptom:")]))


# ---- What the answers mean for urgency ------------------------------------
# Answers may only raise urgency. Each rule names a pattern a clinician would
# act on; none of them can lower a level the symptom rules already set.

_PREGNANCY_DANGER = {"abdominal_pain", "pregnancy_bleeding", "pregnancy_pain", "blurred_vision"}


def _flag(flag: str, en: str, bn: str) -> dict:
    return {"flag": flag, "en": en, "bn": bn}


def history_flags(
    symptoms: set[str], answers: dict[str, str], age: int | None = None, note: str = "",
) -> list[dict]:
    """Emergency flags raised by history answers (and a pregnancy the note states)."""
    flags = []
    if ("chest_pain" in symptoms and answers.get("hx:chest:character") == "pressure"
            and (answers.get("hx:chest:radiation") == "yes" or "sweating" in symptoms)):
        flags.append(_flag("cardiac_chest_pain", "Pressure-like chest pain that spreads or comes with sweating",
                           "চাপ ধরা বুকব্যথা যা ছড়িয়ে যায় বা ঘামের সঙ্গে হয়"))
    if {"headache", "stiff_neck"} <= symptoms and symptoms & {"fever", "high_fever"}:
        flags.append(_flag("meningitis_signs", "Headache with a stiff neck and fever",
                           "জ্বরের সঙ্গে মাথাব্যথা ও ঘাড় শক্ত"))
    pregnant = (answers.get("pregnant") == "yes" or bool(symptoms & _PREGNANCY_SYMPTOMS)
                or pregnancy_stated(note))
    if pregnant and (symptoms & _PREGNANCY_DANGER or answers.get("hx:preg:movement") == "yes"
                     or ("headache" in symptoms and answers.get("severity") == "severe")):
        flags.append(_flag("pregnancy_danger", "A danger sign during pregnancy",
                           "গর্ভাবস্থায় বিপদচিহ্ন"))
    if answers.get("hx:msk:numbness") == "yes":
        flags.append(_flag("back_pain_neuro_deficit", "Back pain with leg numbness or loss of bladder or bowel control",
                           "কোমরব্যথার সঙ্গে পা অবশ বা প্রস্রাব-পায়খানা ধরে রাখতে না পারা"))
    if answers.get("hx:eye:sudden_loss") == "yes":
        flags.append(_flag("sudden_vision_loss", "Sudden loss of vision", "হঠাৎ দৃষ্টি চলে যাওয়া"))
    return flags


def _floor(code: str, level: str, urgent: bool, en: str, bn: str) -> dict:
    return {"code": code, "level": level, "urgent_in_person": urgent, "en": en, "bn": bn}


def history_floor(symptoms: set[str], answers: dict[str, str], duration_days: int | None) -> list[dict]:
    """The lowest level the history allows, with the reason to show the patient."""
    floors = []
    fever = bool(symptoms & {"fever", "high_fever"})
    if symptoms & {"burning_urination", "frequent_urination"} and fever and answers.get("hx:urine:flank") == "yes":
        floors.append(_floor("kidney_infection_signs", "GP_VISIT", True,
                             "Burning urine with fever and side pain can mean a kidney infection: see a doctor today.",
                             "জ্বর ও কোমরের পাশে ব্যথার সঙ্গে প্রস্রাবে জ্বালা কিডনির সংক্রমণ হতে পারে: আজই চিকিৎসক দেখান।"))
    if "cough" in symptoms and ((duration_days or 0) >= 14 or symptoms & {"weight_loss", "night_sweats"}):
        floors.append(_floor("tb_screen", "GP_VISIT", False,
                             "A cough for two weeks or more needs a TB test, free at government DOTS centres.",
                             "দুই সপ্তাহ বা বেশি কাশি থাকলে টিবি পরীক্ষা দরকার, সরকারি ডটস কেন্দ্রে বিনামূল্যে।"))
    if answers.get("hx:cough:sputum") == "blood":
        floors.append(_floor("coughing_blood", "GP_VISIT", True,
                             "Coughing up blood needs an in-person examination today.",
                             "কাশির সঙ্গে রক্ত গেলে আজই সরাসরি চিকিৎসক দেখান।"))
    if answers.get("severity") == "severe" or answers.get("course") == "worse":
        floors.append(_floor("severe_or_worsening", "GP_VISIT", False,
                             "Because it is severe or getting worse, a doctor should see you.",
                             "কষ্ট তীব্র বা বাড়ছে বলে চিকিৎসক দেখানো দরকার।"))
    if answers.get("hx:eye:injury") == "yes":
        floors.append(_floor("eye_injury", "SPECIALIST", True,
                             "An eye injury or chemical in the eye needs an eye doctor today. Rinse with clean water now.",
                             "চোখে আঘাত বা রাসায়নিক পড়লে আজই চক্ষু বিশেষজ্ঞ দেখান। এখনই পরিষ্কার পানি দিয়ে ধুয়ে নিন।"))
    if answers.get("hx:throat:saliva") == "yes":
        floors.append(_floor("cannot_swallow_saliva", "GP_VISIT", True,
                             "Being unable to swallow saliva needs an examination today.",
                             "থুথু গিলতে না পারলে আজই চিকিৎসক দেখান।"))
    if answers.get("hx:fatigue:blood_loss") == "yes":
        floors.append(_floor("possible_blood_loss", "GP_VISIT", True,
                             "Heavy bleeding or black, tarry stools can mean blood loss: see a doctor today.",
                             "অতিরিক্ত রক্তপাত বা কালো আলকাতরার মতো পায়খানা রক্তক্ষরণের লক্ষণ হতে পারে: আজই চিকিৎসক দেখান।"))
    if answers.get("hx:dizzy:fainted") == "yes":
        floors.append(_floor("fainted", "GP_VISIT", True,
                             "Fainting needs an examination today, including a heart check.",
                             "অজ্ঞান হয়ে গেলে আজই পরীক্ষা করান, হৃদযন্ত্রের পরীক্ষাসহ।"))
    if answers.get("hx:skin:mucosa") == "yes":
        floors.append(_floor("skin_mucosa", "SPECIALIST", True,
                             "A rash with sores in the mouth or eyes can be a serious drug reaction: see a doctor today.",
                             "মুখে বা চোখে ঘা সহ র‍্যাশ ওষুধের গুরুতর প্রতিক্রিয়া হতে পারে: আজই চিকিৎসক দেখান।"))
    return floors


def history_summary(answers: dict[str, str], questions: dict[str, Question]) -> list[dict]:
    """The questions answered and the answers, bilingual, in answer order."""
    summary = []
    for key, value in answers.items():
        question = questions.get(key)
        if question is None or not isinstance(value, str) or not value.strip():
            continue
        option = next((o for o in question.options if o["value"] == value), None)
        summary.append({
            "id": key, "question_en": question.text_en, "question_bn": question.text_bn, "answer": value,
            "answer_en": option["label_en"] if option else value,
            "answer_bn": option["label_bn"] if option else value,
        })
    return summary
