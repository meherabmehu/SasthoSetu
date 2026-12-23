# -*- coding: utf-8 -*-
"""BanglaMed-AI entity extraction.

Rule-based extraction of clinical entities from free-text Bangla / Banglish /
English / code-switched symptom notes. Designed to be dependency-free (stdlib
only) so it runs inside the FastAPI serving path with zero latency overhead.

Extracted entities:
    * canonical symptoms (lexicon surface-form matching, longest-match-first)
    * duration in days (Bangla numerals, Bangla number-words, English, Banglish)
    * severity qualifier (severe / mild / intermittent)
    * patient age if stated
    * simple negation ("জ্বর নেই" removes fever)

Known limitations (documented honestly): negation handling is window-based and
approximate; no coreference; misspellings outside lexicon variants are handled
downstream by the char-ngram classifier, not here.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

from .lexicon import BN_DIGITS, BN_NUM_WORDS, QUALIFIERS, SYMPTOMS
from .safety import check_red_flags


# --------------------------------------------------------------------------
# Normalisation
# --------------------------------------------------------------------------
_PUNCT_RE = re.compile(r"[;:!?\u2018\u2019\"'()\[\]{}]")  # \u0964 = দাঁড়ি
# A comma separates clauses. It is kept as a marker rather than deleted,
# because a negation applies to its own clause and the comma is where that
# clause ends: "no fever, cough for 3 days" denies the fever and keeps the
# cough. The Bangla danda does the same job.
_COMMA_RE = re.compile(r"[,।]")


def normalize(text: str) -> str:
    """NFC-normalise, translate Bangla digits, lowercase latin, squeeze spaces."""
    text = unicodedata.normalize("NFC", text or "")
    text = "".join(BN_DIGITS.get(ch, ch) for ch in text)
    text = text.lower()
    text = _COMMA_RE.sub(" , ", text)
    text = _PUNCT_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


# A stutter or a speech recogniser repeating itself, as in "শ্বাস নিতে পারছে
# নিতে পারছে না", splits a phrase the lexicon knows. Immediately repeated runs
# of up to four words are collapsed before symptoms are matched. The lexicon
# forms pass through the same step, so reduplicated wording such as "ঘন ঘন"
# still matches its own entry.
_REPEAT_RE = re.compile(r"(?<!\S)((?:\S+ ){0,3}\S+)(?: \1)+(?!\S)")


def _collapse_repeats(norm: str) -> str:
    previous = None
    while previous != norm:
        previous = norm
        norm = _REPEAT_RE.sub(r"\1", norm)
    return norm


# --------------------------------------------------------------------------
# Surface-form index (built once at import)
# --------------------------------------------------------------------------
def _build_surface_index() -> list[tuple[str, str, int]]:
    pairs: list[tuple[str, str, int]] = []
    for canonical, entry in SYMPTOMS.items():
        level = entry.get("level", 0)
        for lang in ("bn", "bl", "en"):
            for form in entry[lang]:
                pairs.append((_collapse_repeats(normalize(form)), canonical, level))
    # longest first so "তীব্র জ্বর" wins over "জ্বর"
    pairs.sort(key=lambda p: len(p[0]), reverse=True)
    return pairs


_SURFACE_INDEX = _build_surface_index()

# Breathing through the nose is a blocked nose, not breathlessness. "I can't
# breathe through my nose" and "নাক দিয়ে শ্বাস নিতে পারছি না" describe a cold, so
# a breathing-difficulty match inside such a phrase is set aside rather than
# raising the respiratory-distress red flag. The Bangla is normalised like the
# notes are, so its decomposed characters match.
_NASAL_BREATHING = re.compile("|".join([
    r"breath[a-z]* (?:through|from|out of|with) (?:my |the |his |her |your |their )?nose",
    r"nak di(?:ye|e) (?:shash|shas|nishash|nisshash|niswas|nishwas|dom)",
    *(re.escape(normalize(f"নাক দিয়ে {word}")) for word in ("শ্বাস", "নিঃশ্বাস", "নিশ্বাস", "দম")),
]))

# Bangla negation particles follow the symptom ("জ্বর নেই"); English negation
# precedes it ("no fever"). They are matched in different windows accordingly.
# "না" is listed on its own because the symptom's own surface form often
# already absorbs the verb ("বমি হচ্ছে"), leaving only the particle behind.
# The exemption list is consulted first, so "পারছি না" still intensifies.
_NEG_AFTER = ["নেই", "নাই", "হয়নি", "হয় নি", "nei", "nai",
              "না", "হচ্ছে না", "হচ্ছেনা", "হয় না", "hocche na", "hoy na"]
_NEG_BEFORE = ["no", "not", "without", "denies", "na"]
_NEG_AFTER_WORDS = {word for phrase in _NEG_AFTER for word in phrase.split()[-1:]}

# A negation belongs to the clause it sits in. Without this boundary,
# "paresthesia and energy nai" negates the numbness as well, and the stroke
# red flag disappears from a note that reports it. The separators are the ones
# patients actually join complaints with, so "chest pain and no sweating"
# keeps the chest pain and negates only the sweating.
_CLAUSE_SEPARATORS = [
    ",", ".", ";", "!", "?", "।",
    " and ", " ar ", " but ", " kintu ",
    " এবং ", " আর ", " কিন্তু ",
    " ebong ", " ki ",
]

# Phrases where a negation token intensifies rather than negates the symptom.
# "bleeding will not stop" is more severe, not absent - treating it as a
# negation would silently drop a red flag.
_NEG_EXEMPT = [
    "not stop", "not stopping", "wont stop", "won't stop", "not stopped",
    "cannot stop", "can't stop", "cant stop", "not controlled",
    "not responding", "not breathing", "cannot breathe", "can't breathe",
    "cant breathe", "not moving", "not waking", "not conscious",
    "bondho hocche na", "bondho hoy na", "থামছে না", "বন্ধ হচ্ছে না",
    # "cannot" reports an inability, which makes the symptom worse rather
    # than absent: "শ্বাস নিতে পারছি না" is someone who cannot breathe.
    "পারছি না", "পারছে না", "পারছেনা", "parchi na", "parche na",
    "আটকে যাচ্ছে", "atke jacche",
]

_DUR_UNIT_DAYS = {
    "দিন": 1, "din": 1, "day": 1, "days": 1,
    "সপ্তাহ": 7, "shoptaho": 7, "week": 7, "weeks": 7,
    "মাস": 30, "mash": 30, "month": 30, "months": 30,
    "ঘণ্টা": 0, "ঘন্টা": 0, "ghonta": 0, "ghanta": 0, "hour": 0, "hours": 0,
    "বছর": 365, "bochor": 365, "year": 365, "years": 365,
}

_EN_NUMS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4,
            "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_ALL_NUM_WORDS = {**BN_NUM_WORDS, **_EN_NUMS}

_DUR_RE = re.compile(
    r"(\d+|" + "|".join(map(re.escape, _ALL_NUM_WORDS)) + r")\s*"
    r"(দিন|সপ্তাহ|মাস|ঘণ্টা|ঘন্টা|বছর|din|shoptaho|mash|ghonta|ghanta|bochor|days?|weeks?|months?|hours?|years?)"
)
_YESTERDAY = re.compile(r"গতকাল|কাল\s+থেকে|(?<!\w)(?:gotokal|kal\s+theke|yesterday)(?!\w)")
_TODAY = re.compile(r"(?:^|\s)আজ(?:কে)?(?:\s|$)|(?<!\w)(?:ajke|aj|today|this morning)(?!\w)")

_AGE_RE = re.compile(
    r"(?:বয়স|age|boyosh)\s*(\d+)|(\d+)\s*(?:বছর|bochor|years?\s*old|yrs?\b|yo\b)"
)


@dataclass
class ExtractionResult:
    symptoms: list[str] = field(default_factory=list)
    negated_symptoms: list[str] = field(default_factory=list)
    duration_days: Optional[int] = None
    qualifier: Optional[str] = None            # severe | mild | intermittent
    age: Optional[int] = None
    normalized_text: str = ""

    def to_dict(self) -> dict:
        return {
            "symptoms": self.symptoms,
            "negated_symptoms": self.negated_symptoms,
            "duration_days": self.duration_days,
            "qualifier": self.qualifier,
            "age": self.age,
        }


def _clause_bounds(norm: str, start: int, end: int) -> tuple[int, int]:
    """The span of the clause that contains the symptom at [start:end)."""
    left = 0
    right = len(norm)

    for separator in _CLAUSE_SEPARATORS:
        index = norm.rfind(separator, 0, start)
        if index > left:
            left = index + len(separator)
        index = norm.find(separator, end)
        if index != -1 and index < right:
            right = index

    return left, right


def _is_negated(norm: str, start: int, end: int) -> bool:
    """Decide whether the symptom span at [start:end) is negated."""
    clause_start, clause_end = _clause_bounds(norm, start, end)
    after = norm[end:clause_end]
    before = norm[clause_start:start]

    context = (before + " " + norm[start:end] + " " + after).strip()
    if any(phrase in context for phrase in _NEG_EXEMPT):
        return False

    if any(re.search(r"(^|\s)" + re.escape(m) + r"(\s|$)", after) for m in _NEG_AFTER):
        return True

    before_tokens = before.split()
    if before_tokens:
        # Only the tokens immediately before the symptom, inside the same
        # clause. Looking further back reaches into the previous clause and
        # cancels a symptom the patient is actually reporting.
        if any(tok in _NEG_BEFORE for tok in before_tokens[-2:]):
            return True
    return False


def _mask_other_spans(norm: str, chosen, start: int, end: int) -> str:
    """Blank out the other matched symptoms, keeping every offset in place.

    Only spans whose own wording ends in a negation word are hidden. A plain
    symptom between the current one and a negation, as in "জ্বর কাশি নেই",
    leaves the negation reaching both.
    """
    chars = list(norm)
    for other_start, other_end, _canonical in chosen:
        if (other_start, other_end) == (start, end):
            continue
        words = norm[other_start:other_end].split()
        if words and words[-1] in _NEG_AFTER_WORDS:
            for index in range(other_start, other_end):
                chars[index] = " "
    return "".join(chars)


_SPECIFIC_PHRASE_MAX_LEVEL = 3


def _find_symptoms(norm: str) -> tuple[list[str], list[str]]:
    """Match symptom surface forms, resolving overlaps in favour of acuity.

    Longer surface forms are tried first, but when two candidate matches
    overlap the higher-acuity symptom wins. This prevents a generic low-level
    match (for example "বমি") from consuming the span of a red-flag symptom
    (for example "রক্ত বমি").
    """
    spans: list[tuple[int, int, str, int]] = []  # start, end, canonical, level
    for surface, canonical, level in _SURFACE_INDEX:
        if not surface:
            continue
        start = norm.find(surface)
        while start != -1:
            spans.append((start, start + len(surface), canonical, level))
            start = norm.find(surface, start + 1)

    # A more specific phrase beats a generic one inside it ("joint swelling"
    # is joint pain, not oedema), unless the generic one is a danger sign or
    # high acuity: then it keeps the span, as "রক্ত বমি" and "বুকে ব্যথা" do.
    spans = [
        span for span in spans
        if not any(
            other[0] <= span[0] and span[1] <= other[1] and other[1] - other[0] > span[1] - span[0]
            and other[2] != span[2] and span[3] <= _SPECIFIC_PHRASE_MAX_LEVEL and not check_red_flags([span[2]])
            for other in spans
        )
    ]
    # Prefer higher acuity, then longer match, then earlier position.
    spans.sort(key=lambda s: (-s[3], -(s[1] - s[0]), s[0]))
    nasal = [(m.start(), m.end()) for m in _NASAL_BREATHING.finditer(norm)]

    taken: list[tuple[int, int]] = []
    chosen: list[tuple[int, int, str]] = []
    for start, end, canonical, _level in spans:
        if any(start < t_end and end > t_start for t_start, t_end in taken):
            continue
        if canonical == "shortness_of_breath" and any(
            start < n_end and end > n_start for n_start, n_end in nasal
        ):
            continue
        taken.append((start, end))
        chosen.append((start, end, canonical))

    found: list[str] = []
    negated: list[str] = []
    for start, end, canonical in chosen:
        # Several surface forms carry their own negation word: constipation
        # is "পায়খানা হয় না". That word describes the constipation, so it is
        # hidden before a neighbouring symptom's negation is decided.
        # Otherwise "cant see clearly also পায়খানা হয় না", typed without a
        # comma, loses the blurred vision.
        masked = _mask_other_spans(norm, chosen, start, end)
        target = negated if _is_negated(masked, start, end) else found
        if canonical not in target:
            target.append(canonical)

    found = [s for s in found if s not in negated]
    return found, negated


def _find_duration(norm: str) -> Optional[int]:
    best: Optional[int] = None
    for m in _DUR_RE.finditer(norm):
        qty_raw, unit = m.group(1), m.group(2)
        qty = int(qty_raw) if qty_raw.isdigit() else _ALL_NUM_WORDS.get(qty_raw, 1)
        unit_days = _DUR_UNIT_DAYS[unit]
        days = qty * unit_days if unit_days else qty // 24
        best = days if best is None else max(best, days)
    if best is None:
        if _YESTERDAY.search(norm):
            best = 1
        elif _TODAY.search(norm):
            best = 0
    return best


def _find_qualifier(norm: str) -> Optional[str]:
    for kind in ("severe", "mild", "intermittent"):
        for lang in ("bn", "bl", "en"):
            for form in QUALIFIERS[kind][lang]:
                if normalize(form) in norm:
                    return kind
    return None


def _find_age(norm: str) -> Optional[int]:
    m = _AGE_RE.search(norm)
    if not m:
        return None
    val = m.group(1) or m.group(2)
    try:
        age = int(val)
        return age if 0 < age < 120 else None
    except (TypeError, ValueError):
        return None


def extract(text: str) -> ExtractionResult:
    """Extract all clinical entities from a raw symptom note."""
    norm = normalize(text)
    symptoms, negated = _find_symptoms(_collapse_repeats(norm))
    return ExtractionResult(
        symptoms=symptoms,
        negated_symptoms=negated,
        duration_days=_find_duration(norm),
        qualifier=_find_qualifier(norm),
        age=_find_age(norm),
        normalized_text=norm,
    )


if __name__ == "__main__":  # quick smoke test
    samples = [
        "বুকে ব্যথা, শ্বাস নিতে কষ্ট, দুই দিন ধরে জ্বর",
        "amar 3 din dhore matha betha r bomi hocche",
        "High fever with শরীর ব্যথা since yesterday, বয়স ৪৫",
        "জ্বর নেই কিন্তু কাশি আছে এক সপ্তাহ ধরে",
    ]
    for s in samples:
        print(s, "->", extract(s).to_dict())
