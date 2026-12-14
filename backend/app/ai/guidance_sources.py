"""Curated retrieval of public clinical-reference metadata.

This is intentionally a narrow, auditable retrieval layer rather than an LLM
that paraphrases treatment guidance. It returns source cards for clinician
review after the deterministic triage decision has already been made.
"""
from __future__ import annotations
from collections import Counter
from functools import lru_cache
from math import log1p

from .differential import has_dengue_pattern
from .extraction import normalize


_SOURCES = {
    "who_basic_emergency_care": {
        "id": "who_basic_emergency_care",
        "title": "WHO-ICRC Basic Emergency Care: approach to the acutely ill and injured",
        "publisher": "World Health Organization and International Committee of the Red Cross",
        "year": 2018,
        "url": "https://www.who.int/publications/i/item/9789241513081",
        "scope": "First-contact assessment and referral of acute illness and injury in resource-limited settings.",
    },
    "who_emergency_care_toolkit": {
        "id": "who_emergency_care_toolkit",
        "title": "WHO Emergency Care Toolkit",
        "publisher": "World Health Organization",
        "url": "https://www.who.int/teams/integrated-health-services/clinical-services-and-systems/emergency-and-critical-care/emergency-care-toolkit",
        "scope": "Structured emergency assessment, referral and transfer tools for clinical teams.",
    },
    "who_dengue_primary_care": {
        "id": "who_dengue_primary_care",
        "title": "Dengue case management for primary health care and home-based care",
        "publisher": "WHO South-East Asia Regional Office",
        "year": 2025,
        "url": "https://www.who.int/southeastasia/publications/i/item/9789290221272",
        "scope": "Dengue recognition, referral and care pathways for health workers; not a replacement for local protocols.",
    },
    "who_arboviral_guideline": {
        "id": "who_arboviral_guideline",
        "title": "WHO guidelines for clinical management of arboviral diseases",
        "publisher": "World Health Organization",
        "year": 2025,
        "url": "https://www.who.int/publications/i/item/9789240111110",
        "scope": "Clinical management reference for dengue, chikungunya, Zika and yellow fever.",
    },
    "nice_acute_respiratory_assessment": {
        "id": "nice_acute_respiratory_assessment",
        "title": "NICE NG237: Suspected acute respiratory infection in over 16s",
        "publisher": "National Institute for Health and Care Excellence",
        "year": 2023,
        "url": "https://www.nice.org.uk/guidance/ng237/chapter/Recommendations",
        "scope": "First contact and remote assessment of suspected acute respiratory infection in adults.",
    },
    "nhs_abdominal_pain": {
        "id": "nhs_abdominal_pain",
        "title": "NHS guidance on abdominal pain",
        "title_bn": "পেটব্যথা নিয়ে এনএইচএস নির্দেশিকা",
        "publisher": "NHS",
        "url": "https://www.nhs.uk/symptoms/stomach-ache/",
        "scope": "When abdominal pain needs medical assessment.",
        "scope_bn": "পেটব্যথায় কখন চিকিৎসকের মূল্যায়ন দরকার।",
    },
    "niddk_diarrhea": {
        "id": "niddk_diarrhea",
        "title": "NIDDK guidance on diarrhoea and dehydration",
        "title_bn": "পাতলা পায়খানা ও পানিশূন্যতা নিয়ে NIDDK নির্দেশিকা",
        "publisher": "NIDDK",
        "url": "https://www.niddk.nih.gov/health-information/digestive-diseases/diarrhea/symptoms-causes",
        "scope": "Dehydration signs and when to seek medical assessment for diarrhoea.",
        "scope_bn": "পানিশূন্যতার লক্ষণ ও পাতলা পায়খানায় কখন চিকিৎসা নিতে হয়।",
    },
    "nhs_nosebleed": {
        "id": "nhs_nosebleed",
        "title": "NHS guidance on nosebleeds",
        "title_bn": "নাক দিয়ে রক্ত পড়া নিয়ে এনএইচএস নির্দেশিকা",
        "publisher": "NHS",
        "url": "https://www.nhs.uk/conditions/nosebleed/",
        "scope": "Signs that a nosebleed needs medical assessment, including excessive bleeding.",
    },
}

_SEARCH_TOPICS = {
    "who_basic_emergency_care": "emergency first aid resuscitation জরুরি প্রাথমিক চিকিৎসা joruri",
    "who_emergency_care_toolkit": "emergency transfer referral toolkit জরুরি রেফারাল joruri hospital referral",
    "who_dengue_primary_care": "dengue dengue fever ডেঙ্গু ডেঙ্গুজ্বর dengu dengoo",
    "who_arboviral_guideline": "arboviral chikungunya zika yellow fever চিকুনগুনিয়া জিকা চিকুনগুনিয়া",
    "nice_acute_respiratory_assessment": "cough respiratory infection কাশি গলা ব্যথা kashi kash cough",
    "nhs_abdominal_pain": "abdominal stomach ache পেটব্যথা পেট ব্যথা pet betha pet byatha",
    "niddk_diarrhea": "diarrhoea diarrhea dehydration পাতলা পায়খানা পানিশূন্যতা patla paykhana pani shunnota",
    "nhs_nosebleed": "nosebleed nose bleeding epistaxis নাক দিয়ে রক্ত পড়ছে nak diye rokto",
}

_SEARCH_STOP_WORDS = {"a", "and", "in", "is", "of", "the", "what", "with", "ও", "এবং", "কি", "কী", ","}


@lru_cache(maxsize=1)
def _reference_index():
    from sklearn.feature_extraction.text import TfidfVectorizer

    texts = [
        normalize(" ".join((source["title"], source["scope"], _SEARCH_TOPICS[source_id])))
        for source_id, source in _SOURCES.items()
    ]
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), lowercase=False)
    matrix = vectorizer.fit_transform(texts)
    documents = [Counter(text.split()) for text in texts]
    frequencies = Counter(term for terms in documents for term in terms)
    lengths = [sum(document.values()) for document in documents]
    return vectorizer, matrix, documents, frequencies, lengths


def search_guidance_catalog(query: str, limit: int = 3) -> list[dict]:
    """Search approved source titles and scopes, with no generated medical advice."""
    terms = set(normalize(query).split()) - _SEARCH_STOP_WORDS
    if not terms:
        return []
    vectorizer, matrix, documents, frequencies, lengths = _reference_index()
    mean_length = sum(lengths) / len(lengths)
    similarity = (matrix @ vectorizer.transform([" ".join(sorted(terms))]).T).toarray().ravel()
    scores = []
    for index, document in enumerate(documents):
        # Combine exact-term BM25 with character similarity for spelling variants.
        normalizer = 1.5 * (0.25 + 0.75 * lengths[index] / mean_length)
        lexical = sum(
            log1p((len(documents) - frequencies[term] + 0.5) / (frequencies[term] + 0.5))
            * (2.5 * document[term]) / (document[term] + normalizer)
            for term in terms & document.keys()
        )
        if lexical or similarity[index] >= 0.35:
            scores.append((lexical + similarity[index], index))
    ranked = sorted(scores, key=lambda row: (-row[0], row[1]))[:limit]
    sources = list(_SOURCES.values())
    return [dict(sources[index]) for _, index in ranked]


def guidance_source(source_id: str) -> dict | None:
    """Get the published metadata for a known reference identifier."""
    source = _SOURCES.get(source_id)
    return dict(source) if source else None


_RELATED_PUBLICATIONS = (
    ("who_basic_emergency_care", "who_emergency_care_toolkit", "WHO emergency care and referral resources"),
    ("who_dengue_primary_care", "who_arboviral_guideline", "WHO dengue and arboviral disease guidance"),
)


def related_guidance_sources(source_ids: set[str]) -> list[dict]:
    """Return one-hop editorial links between catalog publications."""
    results = []
    for left, right, label in _RELATED_PUBLICATIONS:
        if left in source_ids or right in source_ids:
            results.append({
                "from": guidance_source(left),
                "to": guidance_source(right),
                "relationship": label,
            })
    return results


def retrieve_guidance_sources(
    *, symptoms: list[str], safety_flags: list[str], possible_condition: str = "",
) -> list[dict]:
    """Return only relevant source cards, ordered by acute-safety priority.

    The cards deliberately contain no patient-specific diagnosis, dose or
    treatment plan. A clinician must open and apply the primary source in the
    patient's local context.
    """
    source_ids: list[str] = []
    if safety_flags:
        source_ids.extend(["who_basic_emergency_care", "who_emergency_care_toolkit"])
    condition = possible_condition.lower()
    reported = set(symptoms)
    if "abdominal_pain" in reported:
        source_ids.append("nhs_abdominal_pain")
    if "diarrhea" in reported:
        source_ids.append("niddk_diarrhea")
    if reported & {"cough", "runny_nose", "sore_throat"}:
        source_ids.append("nice_acute_respiratory_assessment")
    if "dengue" in condition or has_dengue_pattern(reported):
        source_ids.extend(["who_dengue_primary_care", "who_arboviral_guideline"])
    seen: set[str] = set()
    return [
        {
            **_SOURCES[source_id],
            "retrieval_note": "Reference for clinician review; not patient-specific treatment advice.",
        }
        for source_id in source_ids
        if not (source_id in seen or seen.add(source_id))
    ]
