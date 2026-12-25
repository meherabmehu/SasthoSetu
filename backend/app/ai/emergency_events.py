# -*- coding: utf-8 -*-
"""Emergencies that are events rather than symptoms.

The red-flag rules in safety.py read the symptoms the lexicon extracted. Some
of the commonest emergencies are not symptoms at all: a child who drank
pesticide, a person who says they want to die, a child pulled out of a pond.
None of those has a lexicon entry, so before this module they reached the
model with nothing matched and came back as a teleconsult.

This layer reads the note itself, in Bangla, Banglish and English, and
returns flags in the same shape as the red-flag rules. Like them it can only
escalate. It is deliberately not part of the red-flag table: that table also
sizes the model's feature vector, and adding an entry there would make every
deployed model refuse to score.

Burns follow the NHS list of burns that need hospital.

The child and pregnancy signs follow the WHO general danger signs (IMCI) and
the WHO danger signs in pregnancy. The anaphylaxis sign follows the NHS
description: swelling of the lips, mouth, tongue or throat.

Negation is handled conservatively. An event is set aside only when a
negation sits right next to it ("no suicidal thoughts", "মরে যেতে চাই না").
A negation further away is ignored, because missing a real event costs far
more than an unnecessary referral.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Optional

from .extraction import _clause_bounds, extract, normalize

# English negations read in the three tokens before the phrase, within its
# clause. Apostrophes are already spaces here, so "don't" arrives as "don t".
_NEG_BEFORE = {
    "no", "not", "never", "without", "denies", "deny", "denied",
    "don", "dont", "didn", "didnt", "doesn", "doesnt", "isn", "isnt",
    "wasn", "wasnt", "hasn", "hasnt", "haven", "havent",
}
# Bangla and Banglish negations follow the phrase and must be the next token.
# They are normalised like the notes are, so decomposed characters match.
_NEG_NEXT = {normalize(word) for word in (
    "না", "নি", "নাই", "নেই", "নয়", "na", "ni", "nai", "nei", "noy",
)}


def _latin(*patterns: str) -> re.Pattern:
    """Latin-script phrases, matched as whole words."""
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(patterns) + r")(?![a-z0-9])")


def _bangla(*phrases: str) -> re.Pattern:
    """Bangla phrases. Each is specific enough to match as a substring."""
    return re.compile("|".join(re.escape(normalize(phrase)) for phrase in phrases))


@dataclass(frozen=True)
class _Event:
    flag: str
    en: str
    bn: str
    patterns: tuple[re.Pattern, ...] = field(default_factory=tuple)


def _negated(norm: str, start: int, end: int) -> bool:
    clause_start, clause_end = _clause_bounds(norm, start, end)
    before = norm[clause_start:start].split()[-3:]
    after = norm[end:clause_end].split()[:1]
    return any(token in _NEG_BEFORE for token in before) or any(
        token in _NEG_NEXT for token in after
    )


def _mentions(norm: str, patterns: Iterable[re.Pattern]) -> bool:
    for pattern in patterns:
        for match in pattern.finditer(norm):
            if not _negated(norm, match.start(), match.end()):
                return True
    return False


_POISONING = _Event(
    "possible_poisoning",
    "Swallowed poison, pesticide or too much medicine — poisoning emergency",
    "বিষ, কীটনাশক বা অতিরিক্ত ওষুধ খাওয়া — বিষক্রিয়ার জরুরি অবস্থা",
    (
        _latin(
            r"(?:drank|drunk|drink|drinking|ate|eaten|swallowed|swallow|took|taken|consumed|ingested)"
            r" (?:some |the |a |an )?(?:poison|rat poison|pesticide|insecticide|kerosene|bleach)",
            r"pesticides?", r"insecticides?", r"rat poison", r"rat killer", r"weed ?killer",
            r"herbicides?", r"organophosphates?", r"overdosed?",
            r"too many (?:pills|tablets|sleeping pills|medicines)", r"poisoned",
            r"(?<!food )poisoning",
            r"bish (?:kh|pan)[a-z]*", r"kitnash[oa]k", r"kitnasok", r"kerosin kh[a-z]*",
            r"ghumer (?:oshudh|osudh|bori) beshi", r"beshi ghumer (?:oshudh|osudh|bori)",
        ),
        _bangla(
            "বিষ খে", "বিষ খা", "বিষ পান", "কীটনাশক", "কীট নাশক", "ইঁদুর মারার", "ইঁদুরের বিষ",
            "কেরোসিন খে", "কেরোসিন খা", "ঘুমের ওষুধ বেশি", "বেশি ঘুমের ওষুধ", "ঘুমের বড়ি বেশি",
            "বিষাক্ত কিছু খে",
        ),
    ),
)

_SELF_HARM = _Event(
    "self_harm_risk",
    "Thoughts of suicide or self-harm — urgent support needed now",
    "আত্মহত্যা বা নিজের ক্ষতি করার চিন্তা — এখনই সহায়তা দরকার",
    (
        _latin(
            r"kill(?:ing)? my ?self", r"suicid[a-z]*", r"end my life", r"end it all",
            r"take my own life", r"want to die", r"wanna die", r"wish i (?:was|were) dead",
            r"(?:don t|dont|do not) want to live", r"no reason to live",
            r"self ?-?harm(?:ing)?", r"harming my ?self", r"cutting my ?self",
            r"hang(?:ing)? my ?self",
            r"att?ohott?y?a", r"atmohott?y?a", r"atmohatya", r"more jete chai", r"morte chai",
            r"bachte chai na", r"beche thakte chai na", r"nijeke shesh kor[a-z]*",
            r"nijeke mere fel[a-z]*",
        ),
        _bangla(
            "আত্মহত্যা", "আত্মহনন", "মরে যেতে চাই", "মরতে চাই", "বাঁচতে চাই না",
            "বেঁচে থাকতে চাই না", "বাঁচার ইচ্ছা নেই", "নিজেকে শেষ করে", "নিজেকে মেরে ফেল",
            "গলায় দড়ি", "গলায় ফাঁস",
        ),
    ),
)

_DROWNING = _Event(
    "drowning_incident",
    "Drowning or near-drowning — needs emergency assessment even if the person seems well",
    "পানিতে ডোবা বা ডুবে যাওয়ার উপক্রম — সুস্থ মনে হলেও জরুরি পরীক্ষা দরকার",
    (
        _latin(
            r"drown[a-z]*", r"near ?-?drowning",
            r"pulled (?:out of|from) (?:the )?(?:water|pond|river|lake|canal|sea|pool)",
            r"fell (?:into|in) (?:the )?(?:water|pond|river|lake|canal|pool|well)",
            r"found (?:floating )?in (?:the )?(?:water|pond|river|pool)",
            r"(?:pani ?te|pukure|nodite|khale) (?:dub|pore)[a-z]*",
        ),
        _bangla(
            "পানিতে ডুব", "পুকুরে ডুব", "নদীতে ডুব", "খালে ডুব", "ডোবায় ডুব",
            "পানিতে পড়ে", "পুকুরে পড়ে", "নদীতে পড়ে", "পানি থেকে তোলা", "পুকুর থেকে তোলা",
            "পানিতে তলিয়ে",
        ),
    ),
)

# NHS advice on burns that need hospital: large or deep, on the face or neck,
# chemical or electrical, or in a child under five. A burn from a fire is
# treated the same way. "Burning" is left out on purpose: it describes urine,
# the stomach, the eyes or a fever far more often than an injury.
_NOT_AN_INJURY = (
    r"(?! (?:in|of) (?:my |the |his |her )?(?:stomach|belly|chest|throat|urine))"
    r"(?! (?:by|from|in) (?:the )?sun)"
)
_BURN = _Event(
    "serious_burn",
    "Serious burn — emergency care needed now",
    "গুরুতর পোড়া — এখনই জরুরি চিকিৎসা দরকার",
    (
        _latin(
            r"(?:badly|severely|seriously|critically|extensively) (?:burned|burnt)" + _NOT_AN_INJURY,
            r"(?:severe|serious|major|critical|deep|extensive|large|third degree|3rd degree) burns?"
            + _NOT_AN_INJURY,
            r"(?:burned|burnt|burns)(?: [a-z]+){0,3} (?:in|by|from) (?:a |an |the )?"
            r"(?:[a-z]+ )?(?:fire|flames?|explosion|blast|crash)",
            r"fire burns?", r"caught fire", r"set (?:himself|herself|themselves|myself) on fire",
            r"(?:clothes|dress|body|hair|he|she|they|son|daughter|child|baby) (?:is |are |was |were )?on fire",
            r"(?:burned|burnt|burns|burn on|burn to)(?: [a-z]+){0,4} (?:face|neck|whole body|genitals)",
            r"(?:face|neck|whole body) (?:is |was |got |has been )?(?:burned|burnt)" + _NOT_AN_INJURY,
            r"(?:chemical|acid|electric|electrical) burns?", r"acid attack", r"electrocuted",
            r"burn(?:ed|t) (?:by|with|from) (?:an? |the )?(?:acid|chemicals?|electricity)",
            r"agune pure", r"agune pur[ae][a-z]*", r"(?:gaye|shorire|sharire) agun leg[a-z]*",
            r"(?:shorir|sharir|puro shorir) pure g[ei][a-z]*", r"acide pur[ae][a-z]*",
        ),
        _bangla(
            "আগুনে পুড়", "আগুনে ঝলস", "অগ্নিদগ্ধ", "আগুনে দগ্ধ", "দগ্ধ হয়ে",
            "গায়ে আগুন লে", "গায়ে আগুন লা", "শরীরে আগুন লে", "শরীরে আগুন লা",
            "শরীর পুড়ে গে", "শরীর পুড়ে গি", "শরীর ঝলসে", "মুখ ঝলসে", "মারাত্মক পুড়", "গুরুতর পুড়",
            "গুরুতর পোড়া", "এসিডে পুড়", "অ্যাসিডে পুড়", "এসিডে ঝলস", "অ্যাসিডে ঝলস",
            "বিদ্যুতে পুড়", "বৈদ্যুতিক পোড়া",
        ),
    ),
)
# "A student is burned" gives no size or depth. A person described as burned is
# treated as serious unless the note says it is minor or only a small part.
_PERSON = (
    r"(?:i|he|she|they|we|students?|child|children|kids?|son|daughter|baby|boys?|girls?|brother|sister"
    r"|father|mother|dad|mom|wife|husband|friends?|uncle|aunt|man|woman|men|women|person|people|patients?)"
)
_BURNED_PERSON = (
    _latin(
        _PERSON + r" (?:is |are |am |was |were |has been |have been |got |has |have )(?:also |all )?(?:burned|burnt)"
        r"(?! out)" + _NOT_AN_INJURY,
        r"(?:burned|burnt) (?:skin )?all over", r"\d+ ?(?:%|percent) (?:of (?:the |his |her )?body )?(?:is )?(?:burns?|burned|burnt)",
        r"(?:burned|burnt) (?:very |so )?(?:badly|severely)",
        r"hot (?:oil|water|tea|milk|rice)(?: [a-z]+){0,6} (?:face|neck|eyes)",
        r"fire (?:burned|burnt) (?:my |our |his |her |the |a )?" + _PERSON,
        r"(?:chele|meye|bachcha|baccha|chatro|baba|bhai|bon|bou|shami) pure g[ei][a-z]*",
    ),
    _bangla(
        "দগ্ধ", *(f"{who} পুড়ে গে" for who in (
            "ছেলে", "মেয়ে", "বাচ্চা", "শিশু", "ছাত্র", "ছাত্রী", "মা", "বাবা", "ভাই", "বোন", "স্বামী",
            "স্ত্রী", "মানুষ", "রোগী",
        )),
    ),
)
_SEVERE = (_latin(r"severe", r"serious"), _bangla("মারাত্মক", "গুরুতর", "তীব্র"))
_MINOR_BURN = (
    _latin(r"fingers?", r"fingertips?", r"thumb", r"toes?", r"tongue", r"lips?", r"minor", r"small",
           r"slight(?:ly)?", r"mild(?:ly)?", r"a little", r"a bit", r"tiny"),
    _bangla("আঙুল", "আঙ্গুল", "জিভ", "সামান্য", "একটু", "হালকা"),
)

_ACCIDENT = _Event(
    "major_accident",
    "Injury in a crash, explosion or fire — emergency care needed now",
    "দুর্ঘটনা, বিস্ফোরণ বা আগুনে আঘাত — এখনই জরুরি চিকিৎসা দরকার",
)
_DISASTER = (
    _latin(r"crash(?:ed)?", r"explosion", r"exploded", r"blast", r"fire", r"building collapsed?",
           r"accident", r"durghotona", r"bisforon", r"agun"),
    _bangla("দুর্ঘটনা", "বিস্ফোরণ", "বিধ্বস্ত", "আগুন", "ধসে পড়"),
)
_INJURED = (
    _latin(r"injured", r"wounded", r"trapped", r"ahoto"),
    _bangla("আহত", "জখম", "আটকা পড়"),
)

_ANY_BURN = (
    _latin(r"scald(?:ed|s)?", r"(?:burned|burnt) (?:his|her|the|my)", r"burn injury", r"got burn(?:ed|t)"),
)

_ANAPHYLAXIS = _Event(
    "possible_anaphylaxis",
    "Swelling of the lips, mouth, tongue or throat — possible severe allergic reaction",
    "ঠোঁট, মুখ, জিভ বা গলা ফুলে যাওয়া — সম্ভাব্য তীব্র অ্যালার্জিক প্রতিক্রিয়া",
    (
        _latin(
            r"anaphyla[a-z]*", r"throat (?:is |feels |keeps )?closing",
            r"throat (?:is )?swelling up", r"tongue (?:is |are |has |feels )?(?:swelling|swollen|swelled)",
            r"swollen tongue", r"swelling (?:of|in) (?:the |my |his |her )?(?:tongue|throat)",
            r"severe allergic reaction", r"allergic shock",
            r"jib(?:h|ha)? fule", r"gola bondho hoye (?:ash|jacch)[a-z]*",
        ),
        _bangla(
            "জিভ ফুলে", "জিহ্বা ফুলে", "গলা বন্ধ হয়ে আস", "গলা বন্ধ হয়ে যাচ্ছে",
            "অ্যানাফাইল্যাক্সিস", "এনাফাইল্যাক্সিস",
        ),
    ),
)
# An allergen together with swelling of the lips, mouth, tongue or throat.
_ALLERGEN = (
    _latin(r"(?:bee|wasp|hornet) stings?", r"stung", r"insect bite", r"allerg[a-z]*",
           r"moumachi", r"bolta", r"hul", r"alarji", r"elarji"),
    _bangla("মৌমাছি", "বোলতা", "ভীমরুল", "হুল", "অ্যালার্জি", "এলার্জি"),
)
_AIRWAY_PART = (
    _latin(r"lips?", r"mouth", r"tongue", r"throat", r"thot", r"jibh?", r"gola", r"mukh"),
    _bangla("ঠোঁট", "জিভ", "জিহ্বা", "গলা", "মুখ"),
)
_SWELLING = (
    _latin(r"swell[a-z]*", r"swollen", r"puff[a-z]*", r"fule", r"fola"),
    _bangla("ফুলে", "ফোলা"),
)

_CHILD_DANGER = _Event(
    "child_danger_sign",
    "Young child unable to drink or breastfeed, or vomiting everything — WHO danger sign",
    "ছোট শিশু পান করতে বা বুকের দুধ খেতে পারছে না, অথবা সব বমি করে দিচ্ছে — WHO-র বিপদচিহ্ন",
    (
        _latin(
            r"not drinking(?! (?:much|enough|well))", r"(?:not able|unable) to drink",
            r"(?:can t|cant|cannot|won t|wont) drink", r"refus[a-z]* to drink",
            r"not (?:breast ?feeding|feeding)", r"(?:unable|not able) to (?:breast ?feed|feed)",
            r"(?:won t|wont) (?:breast ?feed|feed)", r"vomit[a-z]* everything",
            r"throw[a-z]* up everything", r"(?:can t|cant|cannot) keep anything down",
            r"dudh (?:khacche|khay|khabe) na", r"kichu khete parche na",
            r"pani khete parche na", r"(?:ja khay )?sob bomi kore[a-z]*",
        ),
        _bangla(
            "বুকের দুধ খাচ্ছে না", "বুকের দুধ টানছে না", "দুধ খাচ্ছে না", "কিছু খেতে পারছে না",
            "পানি খেতে পারছে না", "কিছুই খাচ্ছে না", "সব বমি করে", "সব বমি হয়ে",
            "কিছুই পেটে থাকছে না",
        ),
    ),
)
_YOUNG_CHILD = (
    _latin(r"bab(?:y|ies)", r"infants?", r"newborns?", r"toddlers?", r"\d+ ?(?:month|months|mo) old",
           r"baccha", r"bachcha", r"shishu"),
    _bangla("শিশু", "বাচ্চা", "নবজাতক"),
)

_PREGNANCY_DANGER = _Event(
    "pregnancy_danger_sign",
    "Headache with blurred vision in pregnancy — possible pre-eclampsia",
    "গর্ভাবস্থায় মাথাব্যথার সাথে ঝাপসা দেখা — সম্ভাব্য প্রি-এক্লাম্পসিয়া",
)
_PREGNANT = (
    _latin(r"pregnan[a-z]*", r"expecting a baby", r"gorbhoboti", r"gorvoboti", r"pete baccha",
           r"ontoshotta"),
    _bangla("গর্ভবতী", "গর্ভাবস্থা", "অন্তঃসত্ত্বা", "পেটে বাচ্চা", "মাসের গর্ভ"),
)
_HEADACHES = {"headache", "sudden_severe_headache"}


def _flag(event: _Event) -> dict:
    return {"flag": event.flag, "en": event.en, "bn": event.bn}


def detect_emergency_events(
    text: str,
    symptoms: Optional[Iterable[str]] = None,
    age: Optional[int] = None,
) -> list[dict]:
    """Flags for emergencies the note describes as events.

    ``symptoms`` and ``age`` default to what the note itself states.
    """
    norm = normalize(text)
    if not norm:
        return []
    if symptoms is None or age is None:
        stated = extract(text)
        symptoms = stated.symptoms if symptoms is None else symptoms
        age = stated.age if age is None else age
    symptoms = set(symptoms)

    flags = [
        _flag(event) for event in (_POISONING, _SELF_HARM, _DROWNING, _BURN)
        if _mentions(norm, event.patterns)
    ]

    if _mentions(norm, _ANAPHYLAXIS.patterns) or (
        _mentions(norm, _ALLERGEN) and _mentions(norm, _AIRWAY_PART) and _mentions(norm, _SWELLING)
    ):
        flags.append(_flag(_ANAPHYLAXIS))

    pregnant = _mentions(norm, _PREGNANT)
    # "পেটে বাচ্চা" is a pregnancy, not a young child.
    young_child = (age is not None and age < 5) or (
        age is None and not pregnant and _mentions(norm, _YOUNG_CHILD)
    )
    if young_child and _mentions(norm, _CHILD_DANGER.patterns):
        flags.append(_flag(_CHILD_DANGER))
    burned = (
        _mentions(norm, _BURNED_PERSON)
        or ("burn_injury" in symptoms and _mentions(norm, _SEVERE))
    ) and not _mentions(norm, _MINOR_BURN)
    if burned or (young_child and ("burn_injury" in symptoms or _mentions(norm, _ANY_BURN))):
        if all(flag["flag"] != _BURN.flag for flag in flags):
            flags.append(_flag(_BURN))
    if _mentions(norm, _DISASTER) and _mentions(norm, _INJURED) and not _mentions(norm, _MINOR_BURN):
        flags.append(_flag(_ACCIDENT))

    if pregnant and symptoms & _HEADACHES and "blurred_vision" in symptoms:
        flags.append(_flag(_PREGNANCY_DANGER))

    return flags
