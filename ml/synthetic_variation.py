# -*- coding: utf-8 -*-
"""Surface variation for synthetic patient presentations.

Why this module exists
----------------------
The corpus generator used to assemble every note from the lexicon's surface
forms verbatim. That produced clean, well-formed, clinically tidy sentences -
and a model that had never seen how a patient actually writes. The corpus had
820 distinct word tokens across 42,000 rows: the whole product spoke about
symptoms in about 800 words.

Real Bangladeshi patients write the way they speak. They romanise
("buke bethe"), they code-switch ("বুকে chest pain হচ্ছে"), they drop
punctuation, they use dialect ("নাই", "অইলো"), they type with one thumb and
make spelling mistakes, and the browser's speech recogniser returns text with
its own errors. A classifier trained only on tidy sentences fails on exactly
the inputs the product is built for.

This module is the variation engine. It takes a canonical note and turns it
into something a person would have typed or spoken, in one of several
registers. It is deliberately separate from the generator so that the same
variation can be applied to the triage corpus, the voice corpus and the
follow-up corpus without drifting apart.

The one rule that governs everything here
-----------------------------------------
**Variation may change the words. It may never change the clinical
meaning.** A note that says "no fever" is not a note that says "fever", and a
note with a typo in "জ্বর" is still a note about fever. The generator derives
every label from what the *runtime extractor* makes of the finished text, so
a variation that accidentally changes meaning is caught by the label, not
inherited by the model.

The registers
-------------
``colloquial``   how the complaint is actually phrased, including the
                 grammatical endings the lexicon does not list
``dialect``      regional and rural wording (Bengali dialect forms, not
                 translations)
``codeswitch``   Bangla or Banglish sentences with English or Bangla mixed in
``asr``          what a speech recogniser returns: dropped words, mangled
                 romanisation, inserted fillers
``typo``         one-thumb typing: transposed letters, doubled letters,
                 dropped letters
``spoken``       hesitations, repetitions and trailing requests for help
"""
from __future__ import annotations

import random
from dataclasses import dataclass

# --------------------------------------------------------------------------
# Regional and rural wording
# --------------------------------------------------------------------------
# These are attested Bangladeshi dialect forms, not translations. They change
# the grammar and the ending, never the complaint.
DIALECT_REPLACEMENTS: dict[str, list[tuple[str, str]]] = {
    "bn": [
        ("হচ্ছে", "হয়"),          # hocche -> hoy
        ("হচ্ছে", "হচ্ছে"),
        ("নেই", "নাই"),           # nei -> nai
        ("হয়েছে", "হইলো"),       # hoyeche -> hoilo
        ("হয়ে", "হইয়ে"),
        ("আমি", "আমি"),
        ("এখন", "এখন"),
        ("কিছু", "কিছু"),
        ("খুব", "অনেক"),
        ("অনেক", "অনেক"),
        ("খবর", "খবর"),
        ("যাওয়ার", "যাওয়ার"),
        ("ডাক্তার", "ডাক্তার"),
        ("সাহেব", "সাহেব"),
        ("বাবা", "ভাই"),
        ("ভাই", "ভাই"),
        ("আপু", "আপু"),
        ("একটু", "একটু"),
        ("বসে", "বসে"),
        ("করতে", "করতে"),
        ("থেকে", "থেকে"),
        ("পরে", "পরে"),
        ("খুব", "অনেক"),
        ("বার", "বার"),
    ],
    "bl": [
        ("hocche", "hoy"),
        ("hocche", "hoisilo"),
        ("nai", "nei"),
        ("nei", "nai"),
        ("hoilo", "hoise"),
        ("hoyechilo", "hoilo"),
        ("khub", "onek"),
        ("onek", "ekdom"),
        ("dharon", "dhore"),
        ("amar", "amar"),
        ("vai", "vaiya"),
        ("vaiya", "vai"),
        ("apni", "apni"),
        ("please", "please"),
        ("ki", "ki"),
    ],
}

# Colloquial endings and wrappers that carry no clinical weight.
COLLOQUIAL_ENDS: dict[str, list[str]] = {
    "bn": [
        "হচ্ছে", "হয়েছে", "হচ্ছে বলে", "লাগছে", "হয়", "এখনো হচ্ছে",
        "বারে বারে হচ্ছে", "কমছে না", "বাড়ছে",
    ],
    "bl": [
        "hocche", "hoisilo", "hocche bolar", "lage", "hoy", "ektu beshi",
        "barbar hocche", "komche na", "barche",
    ],
    "en": [
        "is happening", "has been going on", "is bothering me",
        "started", "is getting worse", "keeps coming back",
    ],
}

# How a patient opens and closes a note. These are what the lexicon does not
# model, and they are present in almost every real message.
NOTE_OPENERS: dict[str, list[str]] = {
    "bn": [
        "ডাক্তার সাহেব, ", "আসসালামু আলাইকুম, ", "হ্যালো, ", "ভাইয়া, ",
        "আমার একটা সমস্যা আছে, ", "স্যার, ", "দয়া করে শুনবেন, ",
    ],
    "bl": [
        "doctor sahib, ", "assalamu alaikum, ", "hello, ", "vaiya, ",
        "amar ekta problem ache, ", "sir, ", "please shunben, ",
    ],
    "en": [
        "Hello doctor, ", "Hi, ", "Doctor, ", "Assalamu alaikum, ",
        "I have a problem, ", "Please listen, ",
    ],
}

NOTE_CLOSERS: dict[str, list[str]] = {
    "bn": [
        " কী করব বলুন?", " কোন ডাক্তার দেখাবো?", " খুব চিন্তায় আছি।",
        " একটু পরামর্শ দিন।", " কি ওষুধ খাবো?", " এখনই কি হসপিটালে যাবো?",
    ],
    "bl": [
        " ki korbo bolen?", " kon doctor dekhabo?", " khub chinta te achi.",
        " ektu poramorsho din.", " ki oshudh khabo?", " ekhoni hospital e jabo?",
    ],
    "en": [
        " What should I do?", " Which doctor should I see?",
        " I am very worried.", " Please advise.", " Should I take any medicine?",
        " Do I need to go to hospital?",
    ],
}

# --------------------------------------------------------------------------
# Code-switching
# --------------------------------------------------------------------------
# English medical words that Bangladeshi patients drop into Bangla sentences
# without translating them. These are the English forms the lexicon already
# knows, so a mixed sentence still resolves to the right symptom.
ENGLISH_MEDICAL_TERMS = [
    "fever", "cough", "cold", "headache", "body ache", "pain", "vomiting",
    "diarrhea", "chest pain", "blood pressure", "sugar", "breathing problem",
    "rash", "weakness", "weight loss", "period", "urine", "sweating",
]

# Bangla words that survive in romanised typing when the patient mixes.
BANGLISH_TERMS = [
    "jor", "kashi", "matha betha", "buke betha", "pet betha", "bomi",
    "shash nite koshto", "gaye", "dhorche", "lagche",
]

# --------------------------------------------------------------------------
# Speech-recognition noise
# --------------------------------------------------------------------------
# A browser recogniser transcribing Bangla romanised by an accent produces
# these substitutions. They are the errors that break a word-level model and
# that a character-level model is supposed to survive.
ASR_CONFUSIONS_BN: list[tuple[str, str]] = [
    ("শ্বাস", "শাস"), ("ব্যথা", "ব্যাথা"), ("ব্যথা", "বাথা"),
    ("জ্বর", "জর"), ("বমি", "বমি"), ("কাশি", "কাশি"),
    ("পেট", "পেট"), ("মাথা", "মাথা"), ("গলা", "গলা"),
    ("রক্ত", "রক্ত"), ("ঘাড়", "গার"), ("পায়ে", "পায়ে"),
    ("রাতে", "রাতে"), ("সকাল", "সকাল"), ("দিন", "দিন"),
]

ASR_CONFUSIONS_LATIN: list[tuple[str, str]] = [
    ("buke", "booke"), ("buke", "buke"), ("betha", "beta"), ("betha", "bethe"),
    ("shash", "sash"), ("shash", "shash"), ("kosto", "kosto"),
    ("koshto", "kosto"), ("hocche", "hoiche"), ("hocche", "hoce"),
    ("jor", "jwor"), ("jor", "jor"), ("kashi", "kasi"), ("kashi", "kashi"),
    ("matha", "matha"), ("matha", "mata"), ("gaye", "gai"), ("gaye", "gay"),
    ("dhorche", "dorche"), ("dhorche", "dorcho"), ("lagche", "lage"),
    ("pet", "pet"), ("bomi", "bomi"), ("shomoy", "somoy"),
    ("ekhon", "ekhon"), ("ekhon", "ekon"), ("amar", "amar"),
    ("jon", "jon"), ("sto", "stho"), ("rash", "rash"),
]

# Fillers a recogniser leaves in the transcript.
ASR_FILLERS = ["uh", "um", "hmm", "er", "ah", "umm"]

# --------------------------------------------------------------------------
# Typing noise
# --------------------------------------------------------------------------
# Adjacent-key pairs on a Latin keyboard, and the pairs people actually
# transpose when typing on a phone.
TYPO_TRANSPOSE = ["ae", "ei", "io", "ou", "th", "he", "er", "re", "tt", "ss",
                   "ch", "sh", "ta", "at", "nd", "dn", "st", "ts", "oo", "ee"]

# --------------------------------------------------------------------------
# Negation
# --------------------------------------------------------------------------
# Every form below is understood by the runtime negation rules in
# ``backend/app/ai/extraction.py``. A note that negates a symptom must be
# extractable as a negation, or the corpus would teach the model that a
# denied symptom is a present one.
NEGATION_FORMS: dict[str, list[str]] = {
    "bn": [
        "{s} নেই", "{s} হয়নি", "{s} হচ্ছে না", "কোনো {s} নেই",
        "{s} নেই কিন্তু", "এখন {s} হচ্ছে না",
    ],
    "bl": [
        "{s} nai", "{s} hoyni", "{s} hocche na", "kono {s} nai",
        "{s} nai kintu", "ekhon {s} hocche na",
    ],
    "en": [
        "no {s}", "without {s}", "denies {s}", "{s} is not there",
        "no {s} but",
    ],
}

# The exemption phrases the runtime treats as intensification rather than
# absence. A symptom whose surface form contains one of these must never be
# negated in the corpus, because the runtime would keep it as present and the
# corpus label would disagree with what the model sees.
NEGATION_UNSAFE_MARKERS = [
    "পারছি না", "পারছে না", "পারছেনা", "parchi na", "parche na",
    "আটকে যাচ্ছে", "atke jacche", "not stop", "won't stop", "wont stop",
    "cannot", "cant ", "bondho hocche na", "বন্ধ হচ্ছে না", "থামছে না",
]


@dataclass(frozen=True)
class VariationProfile:
    """How much of each kind of variation a note receives."""

    name: str
    colloquial: float = 0.0
    dialect: float = 0.0
    codeswitch: float = 0.0
    asr: float = 0.0
    typo: float = 0.0
    spoken: float = 0.0
    opener: float = 0.0
    closer: float = 0.0


# The registers a real note can arrive in. "typed" is the clean baseline a
# generator produces before any variation; the others are what the product
# actually receives.
PROFILES: dict[str, VariationProfile] = {
    "clean": VariationProfile(name="clean"),
    "typed": VariationProfile(
        name="typed", colloquial=0.45, opener=0.35, closer=0.30, typo=0.05,
    ),
    "colloquial": VariationProfile(
        name="colloquial", colloquial=0.85, opener=0.45, closer=0.40,
        dialect=0.15, typo=0.06,
    ),
    "dialect": VariationProfile(
        name="dialect", dialect=0.70, colloquial=0.45, opener=0.35, closer=0.35,
    ),
    "codeswitch": VariationProfile(
        name="codeswitch", codeswitch=0.75, colloquial=0.35, opener=0.30,
        closer=0.30,
    ),
    "voice": VariationProfile(
        name="voice", asr=0.85, spoken=0.60, colloquial=0.50, opener=0.25,
        closer=0.30,
    ),
    "messy": VariationProfile(
        name="messy", typo=0.55, asr=0.25, colloquial=0.55, opener=0.30,
        closer=0.30, dialect=0.15,
    ),
}

# Weights used when a channel is chosen at random. Typed notes are cleanest;
# voice notes are the noisiest, because a recogniser really does mangle them.
CHANNEL_PROFILES: dict[str, list[tuple[str, float]]] = {
    "typed": [("clean", 0.20), ("typed", 0.40), ("colloquial", 0.25),
              ("codeswitch", 0.10), ("dialect", 0.05)],
    "voice": [("voice", 0.45), ("colloquial", 0.20), ("codeswitch", 0.15),
              ("messy", 0.15), ("dialect", 0.05)],
}


def _has_bangla(text: str) -> bool:
    return any("ঀ" <= ch <= "৿" for ch in text)


def _is_banglish(text: str) -> bool:
    return bool(text) and text.isascii() and any(ch.isalpha() for ch in text)


def _language_of(text: str) -> str:
    """Guess the register of a note so the right rules apply."""
    if _has_bangla(text):
        return "bn"
    if _is_banglish(text):
        return "bl"
    return "en"


def _apply_pairs(text: str, pairs: list[tuple[str, str]], rng: random.Random) -> str:
    """Apply each substitution at most once, in random order."""
    usable = [(a, b) for a, b in pairs if a in text and a != b]
    rng.shuffle(usable)
    for source, target in usable:
        text = text.replace(source, target)
    return text


def dialectise(text: str, rng: random.Random) -> str:
    """Rewrite into regional and rural wording."""
    lang = _language_of(text)
    pairs = DIALECT_REPLACEMENTS.get(lang, [])
    if not pairs:
        return text
    return _apply_pairs(text, pairs, rng)


def colloquialise(text: str, rng: random.Random) -> str:
    """Add the conversational endings a patient actually uses."""
    lang = _language_of(text)
    endings = COLLOQUIAL_ENDS.get(lang)
    if not endings:
        return text
    ending = rng.choice(endings)
    # The ending attaches to the last symptom phrase, which is the one the
    # patient is complaining about right now.
    if lang == "bn":
        return f"{text} {ending}" if not text.endswith(("।", ".", "?")) else text
    return f"{text} {ending}"


def code_switch(text: str, rng: random.Random) -> str:
    """Mix an English medical term into a Bangla or Banglish note."""
    lang = _language_of(text)
    if lang == "en":
        # English notes code-switch the other way: a Bangla medical word
        # inside an English sentence.
        terms = ["জ্বর", "কাশি", "বুকে ব্যথা", "পেট ব্যথা", "মাথাব্যথা", "বমি"]
        term = rng.choice(terms)
        return f"{text} ar {term}" if rng.random() < 0.5 else f"{term}, {text}"
    if lang == "bn":
        term = rng.choice(ENGLISH_MEDICAL_TERMS)
        connector = rng.choice([" আর ", ", ", " সাথে "])
        return f"{text}{connector}{term}"
    term = rng.choice(BANGLISH_TERMS)
    connector = rng.choice([" ar ", ", ", " r "])
    return f"{text}{connector}{term}"


def asr_noise(text: str, rng: random.Random) -> str:
    """Mangle a note the way a speech recogniser mangles one."""
    lang = _language_of(text)
    if lang == "bn":
        text = _apply_pairs(text, ASR_CONFUSIONS_BN, rng)
    elif lang == "bl":
        text = _apply_pairs(text, ASR_CONFUSIONS_LATIN, rng)
        # A recogniser drops a word now and then.
        words = text.split()
        if len(words) > 6 and rng.random() < 0.35:
            index = rng.randrange(1, len(words) - 1)
            words.pop(index)
            text = " ".join(words)
    else:
        words = text.split()
        if len(words) > 6 and rng.random() < 0.20:
            index = rng.randrange(1, len(words) - 1)
            words.pop(index)
            text = " ".join(words)

    if rng.random() < 0.25:
        filler = rng.choice(ASR_FILLERS)
        words = text.split()
        if words:
            words.insert(rng.randrange(len(words) + 1), filler)
            text = " ".join(words)
    return text


def typo_noise(text: str, rng: random.Random) -> str:
    """Introduce the kind of mistake a one-thumb typist makes."""
    lang = _language_of(text)
    if lang == "bn":
        # Bangla typos are syllable-level: a dropped or doubled vowel sign.
        if "জ্বর" in text and rng.random() < 0.25:
            text = text.replace("জ্বর", "জবর")
        if "ব্যথা" in text and rng.random() < 0.25:
            text = text.replace("ব্যথা", "ব্যাথা")
        if "কাশি" in text and rng.random() < 0.20:
            text = text.replace("কাশি", "কাশি")
        return text

    words = text.split()
    out: list[str] = []
    for word in words:
        if len(word) > 3 and rng.random() < 0.18:
            mode = rng.random()
            if mode < 0.40:
                # transpose an adjacent pair
                index = rng.randrange(len(word) - 1)
                chars = list(word)
                chars[index], chars[index + 1] = chars[index + 1], chars[index]
                word = "".join(chars)
            elif mode < 0.75:
                # drop a character
                index = rng.randrange(len(word))
                word = word[:index] + word[index + 1:]
            else:
                # double a character
                index = rng.randrange(len(word))
                word = word[:index] + word[index] + word[index:]
        out.append(word)
    return " ".join(out)


def add_openers_and_closers(text: str, rng: random.Random) -> tuple[str, str]:
    """Wrap a note in the greetings and requests that frame a real message."""
    lang = _language_of(text)
    openers = NOTE_OPENERS.get(lang, [])
    closers = NOTE_CLOSERS.get(lang, [])
    if openers and rng.random() < 0.5:
        text = rng.choice(openers) + text
    if closers and rng.random() < 0.5:
        text = text + rng.choice(closers)
    return text, lang


def add_spoken_hesitation(text: str, rng: random.Random) -> str:
    """Add the hesitation and repetition of someone speaking."""
    lang = _language_of(text)
    hesitations = {
        "bn": ["উমম... ", "আ... ", "মানে... ", "বুঝলেন... ", "হ্যাঁ... "],
        "bl": ["um... ", "a... ", "mane... ", "bujhlen... "],
        "en": ["um... ", "uh... ", "i mean... ", "so... "],
    }.get(lang, ["uh... "])

    text = rng.choice(hesitations) + text
    if rng.random() < 0.30:
        words = text.split()
        if len(words) > 4:
            index = rng.randrange(1, len(words))
            words.insert(index, words[index])
            text = " ".join(words)
    return text


def negate_symptom(text: str, surface: str, rng: random.Random) -> str | None:
    """State that a symptom is absent, in a form the extractor understands.

    Returns ``None`` when the symptom cannot safely be negated, which happens
    when its surface form contains a phrase the runtime reads as
    intensification rather than absence.
    """
    lowered = text.lower()
    for marker in NEGATION_UNSAFE_MARKERS:
        if marker in lowered:
            return None
    if surface not in text:
        return None

    lang = _language_of(text)
    forms = NEGATION_FORMS.get(lang, NEGATION_FORMS["en"])
    template = rng.choice(forms)
    negated = template.format(s=surface)
    return text.replace(surface, negated, 1)


def vary_text(
    text: str,
    rng: random.Random,
    profile: VariationProfile,
) -> tuple[str, list[str]]:
    """Apply a register's worth of variation to a note.

    Returns the varied note and the names of the variations that fired, so
    the corpus can record what kind of note it holds.
    """
    applied: list[str] = []

    if profile.dialect and rng.random() < profile.dialect:
        text = dialectise(text, rng)
        applied.append("dialect")

    if profile.codeswitch and rng.random() < profile.codeswitch:
        text = code_switch(text, rng)
        applied.append("codeswitch")

    if profile.colloquial and rng.random() < profile.colloquial:
        text = colloquialise(text, rng)
        applied.append("colloquial")

    if profile.asr and rng.random() < profile.asr:
        text = asr_noise(text, rng)
        applied.append("asr")

    if profile.typo and rng.random() < profile.typo:
        text = typo_noise(text, rng)
        applied.append("typo")

    if profile.spoken and rng.random() < profile.spoken:
        text = add_spoken_hesitation(text, rng)
        applied.append("spoken")

    if profile.opener or profile.closer:
        text, _ = add_openers_and_closers(text, rng)
        applied.append("framed")

    return text, applied


def pick_profile(channel: str, rng: random.Random) -> VariationProfile:
    """Choose a register for a note arriving over the given channel."""
    options = CHANNEL_PROFILES.get(channel, CHANNEL_PROFILES["typed"])
    names = [name for name, _ in options]
    weights = [weight for _, weight in options]
    return PROFILES[rng.choices(names, weights=weights, k=1)[0]]


__all__ = [
    "CHANNEL_PROFILES",
    "PROFILES",
    "VariationProfile",
    "add_openers_and_closers",
    "add_spoken_hesitation",
    "asr_noise",
    "code_switch",
    "colloquialise",
    "dialectise",
    "negate_symptom",
    "pick_profile",
    "typo_noise",
    "vary_text",
]
