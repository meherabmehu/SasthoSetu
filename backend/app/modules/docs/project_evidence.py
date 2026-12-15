"""Retrieve passages from the allowlisted public SasthoSetu documentation."""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from textwrap import wrap

from sklearn.feature_extraction.text import TfidfVectorizer

from app.ai.extraction import normalize

_ROOT = Path(__file__).resolve().parents[4]
_SOURCES = {
    "docs/AI_NATIVE_ARCHITECTURE.md": "AI architecture",
    "docs/CLINICAL_PILOT_PROTOCOL.md": "Clinician pilot protocol",
    "docs/DATA_LIFECYCLE_EVIDENCE.md": "Data lifecycle evidence",
    "docs/UPTIME_MONITORING.md": "Monitoring and recovery",
}
_REPOSITORY = "https://github.com/meherabmehu/SasthoSetu"
_TOPICS = {
    "এআই": "ai architecture",
    "চিকিৎসক পর্যালোচনা": "clinician review",
    "ডেটা উৎস": "dataset provenance",
    "ব্যাকআপ": "backup restore",
    "ব্যাকআপ পুনরুদ্ধার": "backup restore",
    "data utsho": "dataset provenance",
    "doctor review": "clinician review",
}
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*$")
_STOP_WORDS = {"a", "an", "and", "in", "of", "the", "to", "with"}


@dataclass(frozen=True)
class Passage:
    path: str
    document: str
    heading: str
    first_line: int
    last_line: int
    text: str

    @property
    def citation_id(self) -> str:
        digest = hashlib.sha256(f"{self.path}\n{self.heading}\n{self.text}".encode("utf-8")).hexdigest()
        return digest[:20]


def _passages(path: str, document: str, markdown: str):
    heading = document
    pending: list[tuple[int, str]] = []
    inside_code = False
    for line_number, line in enumerate(markdown.splitlines() + [""], start=1):
        stripped = line.strip()
        fence = stripped.startswith(("`" * 3, "~" * 3))
        heading_match = _HEADING.match(stripped) if not inside_code else None
        if not stripped or fence or heading_match or len(pending) >= 10:
            if pending:
                first, last = pending[0][0], pending[-1][0]
                for snippet in wrap(" ".join(fragment for _, fragment in pending), width=900):
                    yield Passage(path, document, heading, first, last, snippet)
                pending.clear()
        if fence:
            inside_code = not inside_code
        elif heading_match:
            heading = heading_match.group(1)
        elif stripped and not inside_code:
            pending.append((line_number, stripped))


@lru_cache(maxsize=1)
def _index():
    passages = []
    seen = set()
    for path, title in _SOURCES.items():
        source = _ROOT / path
        if not source.is_file():
            continue
        for passage in _passages(path, title, source.read_text(encoding="utf-8")):
            if passage.citation_id not in seen:
                seen.add(passage.citation_id)
                passages.append(passage)
    if not passages:
        return (), None, None
    return passages, *_vectors(passages)


def _vectors(passages):
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), lowercase=False)
    vectors = vectorizer.fit_transform([
        normalize(f"{row.heading} {row.heading} {row.text}") for row in passages
    ])
    return vectorizer, vectors


def _search(rows, vectorizer, vectors, topic):
    if not topic:
        return []
    similarity = (vectors @ vectorizer.transform([topic]).T).toarray().ravel()
    terms = set(re.findall(r"[a-z0-9]+", topic)) - _STOP_WORDS
    qualified = []
    for index, row in enumerate(rows):
        words = set(re.findall(r"[a-z0-9]+", f"{row.heading} {row.text}".lower()))
        matched = len(words & terms)
        if (matched and matched * 2 >= len(terms)) or similarity[index] >= 0.28:
            exact = matched / max(len(terms), 1)
            heading_matches = len(terms & set(re.findall(r"[a-z0-9]+", row.heading.lower())))
            qualified.append((similarity[index] + 0.4 * exact + 0.09 * heading_matches, index))
    return [index for _, index in sorted(qualified, key=lambda pair: (-pair[0], pair[1]))[:3]]


def find_project_evidence(query: str) -> list[dict]:
    """Return extractive evidence with revision and line citations."""
    rows, vectorizer, vectors = _index()
    if not rows:
        return []
    topic = normalize(query)
    revision = os.environ.get("RENDER_GIT_COMMIT", "")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        revision = "main"
    results = []
    for index in _search(rows, vectorizer, vectors, _TOPICS.get(topic, topic)):
        row = rows[index]
        results.append({
            "id": row.citation_id,
            "document": row.document,
            "heading": row.heading,
            "excerpt": row.text,
            "url": f"{_REPOSITORY}/blob/{revision}/{row.path}#L{row.first_line}-L{row.last_line}",
        })
    return results
