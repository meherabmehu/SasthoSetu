"""Benchmark passage retrieval over the repository's own documentation.

The corpus is every Markdown file under ``docs/`` split into the same cited
passages the API serves. Queries are generated, so the gold answer is known
without hand labelling:

* ``heading``: a section title, asked as a topic ("backup restore drill").
* ``fragment``: eight consecutive content words from a passage with two
  dropped and one misspelt, the way a reader half-remembers a sentence.
* ``shuffled``: the same fragment with its words reordered.
* ``off_topic``: vocabulary that appears nowhere in the corpus; the right
  answer is to return nothing.

Each retrieval mode is scored with recall@1, recall@3 and MRR on the
answerable queries and with its abstention rate on the off-topic ones. The
``legacy`` mode is the char-TF-IDF ranker the project used before hybrid
retrieval, kept here so the comparison stays reproducible.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sklearn.feature_extraction.text import TfidfVectorizer  # noqa: E402

from app.ai.extraction import normalize  # noqa: E402
from app.ai.hybrid_retrieval import HybridIndex, content_terms  # noqa: E402
from app.modules.docs.project_evidence import _passages  # noqa: E402

SEED = 20261223
OUTPUT = ROOT / "backend" / "app" / "modules" / "docs" / "retrieval_benchmark.json"
OFF_TOPIC = (
    "quantum chromodynamics gluon confinement", "medieval falconry tournament rules",
    "volcanic basalt lava viscosity", "cryptocurrency mining rig overclock",
    "baroque harpsichord tuning temperament", "submarine sonar ping frequency",
    "origami crane folding sequence", "formula one pit stop tyre",
    "jazz saxophone improvisation scales", "glacier ice core sampling",
    "chess endgame rook pawn", "orbital rocket staging propellant",
)
_LEGACY_STOP = {"a", "an", "and", "in", "of", "the", "to", "with"}


class LegacyIndex:
    """The pre-hybrid ranker: char TF-IDF plus a word-overlap bonus."""

    def __init__(self, texts):
        self.texts = texts
        self.vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), lowercase=False)
        self.vectors = self.vectorizer.fit_transform([normalize(text) for text in texts])

    def search(self, query, limit=3):
        topic = normalize(query)
        similarity = (self.vectors @ self.vectorizer.transform([topic]).T).toarray().ravel()
        terms = set(re.findall(r"[a-z0-9]+", topic)) - _LEGACY_STOP
        qualified = []
        for index, text in enumerate(self.texts):
            words = set(re.findall(r"[a-z0-9]+", text.lower()))
            matched = len(words & terms)
            if (matched and matched * 2 >= len(terms)) or similarity[index] >= 0.28:
                qualified.append((similarity[index] + 0.4 * matched / max(len(terms), 1), index))
        return [index for _, index in sorted(qualified, key=lambda pair: (-pair[0], pair[1]))[:limit]]


def corpus():
    rows, seen = [], set()
    for path in sorted((ROOT / "docs").rglob("*.md")):
        relative = path.relative_to(ROOT).as_posix()
        for row in _passages(relative, path.stem, path.read_text(encoding="utf-8")):
            if row.citation_id not in seen and len(row.text) >= 80:
                seen.add(row.citation_id)
                rows.append(row)
    return rows


def _misspell(word, rng):
    if len(word) < 5:
        return word
    position = rng.randrange(1, len(word) - 2)
    return word[:position] + word[position + 1] + word[position] + word[position + 2:]


def queries(rows, rng, per_kind):
    by_heading = {}
    for index, row in enumerate(rows):
        by_heading.setdefault((row.path, row.heading), set()).add(index)
    headings = [
        (heading, gold) for (_, heading), gold in by_heading.items()
        if len(content_terms(heading)) >= 2 and heading != Path(heading).stem
    ]
    rng.shuffle(headings)
    result = [{"kind": "heading", "query": heading, "gold": sorted(gold)} for heading, gold in headings[:per_kind]]

    candidates = list(range(len(rows)))
    rng.shuffle(candidates)
    fragments = 0
    for index in candidates:
        words = [word for word in re.findall(r"[^\s`*_#|()\[\]]+", rows[index].text) if len(word) > 2]
        if len(words) < 14:
            continue
        start = rng.randrange(0, len(words) - 8)
        window = words[start:start + 8]
        for _ in range(2):
            window.pop(rng.randrange(len(window)))
        target = rng.randrange(len(window))
        window[target] = _misspell(window[target], rng)
        gold = sorted(other for other, row in enumerate(rows) if row.text == rows[index].text)
        result.append({"kind": "fragment", "query": " ".join(window), "gold": gold})
        shuffled = window[:]
        rng.shuffle(shuffled)
        result.append({"kind": "shuffled", "query": " ".join(shuffled), "gold": gold})
        fragments += 1
        if fragments >= per_kind:
            break
    result.extend({"kind": "off_topic", "query": query, "gold": []} for query in OFF_TOPIC)
    return result


def score(search, cases):
    summary = {}
    for kind in sorted({case["kind"] for case in cases}):
        subset = [case for case in cases if case["kind"] == kind]
        if kind == "off_topic":
            abstained = sum(1 for case in subset if not search(case["query"]))
            summary[kind] = {"queries": len(subset), "abstention_rate": round(abstained / len(subset), 4)}
            continue
        first = top3 = reciprocal = 0.0
        for case in subset:
            hits = search(case["query"])
            gold = set(case["gold"])
            rank = next((position for position, index in enumerate(hits, 1) if index in gold), None)
            first += rank == 1
            top3 += rank is not None
            reciprocal += 1 / rank if rank else 0
        total = len(subset)
        summary[kind] = {
            "queries": total, "recall_at_1": round(first / total, 4),
            "recall_at_3": round(top3 / total, 4), "mrr_at_3": round(reciprocal / total, 4),
        }
    answerable = [value for key, value in summary.items() if key != "off_topic"]
    weight = sum(value["queries"] for value in answerable)
    summary["answerable_overall"] = {
        metric: round(sum(value[metric] * value["queries"] for value in answerable) / weight, 4)
        for metric in ("recall_at_1", "recall_at_3", "mrr_at_3")
    }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-kind", type=int, default=200)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    rows = corpus()
    texts = [f"{row.heading} {row.heading} {row.text}" for row in rows]
    cases = queries(rows, random.Random(SEED), args.per_kind)
    hybrid = HybridIndex(texts)
    legacy = LegacyIndex(texts)
    modes = {
        "legacy_char_tfidf": legacy.search,
        "bm25_only": lambda query: [hit.index for hit in hybrid.search(query, mode="bm25")],
        "char_tfidf_only": lambda query: [hit.index for hit in hybrid.search(query, mode="sparse")],
        "lsa_dense_only": lambda query: [hit.index for hit in hybrid.search(query, mode="dense")],
        "hybrid_rrf": lambda query: [hit.index for hit in hybrid.search(query)],
    }
    report = {
        "benchmark": "sasthosetu-doc-retrieval-v1",
        "seed": SEED,
        "corpus": {"source": "docs/**/*.md", "passages": len(rows),
                   "dense_dimensions": hybrid.dense_dimensions},
        "method": "Okapi BM25 + char n-gram TF-IDF + LSA (TruncatedSVD) dense vectors, "
                  "fused with reciprocal rank fusion (k=60); abstention gated on term "
                  "coverage or char similarity >= 0.28. All local; no hosted embeddings.",
        "query_kinds": {kind: sum(case["kind"] == kind for case in cases)
                        for kind in sorted({case["kind"] for case in cases})},
        "results": {name: score(search, cases) for name, search in modes.items()},
        "limitations": "Queries are generated from the corpus itself, so this measures "
                       "lookup robustness to wording and spelling noise, not answer "
                       "correctness for real user questions.",
    }
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({name: value["answerable_overall"] | {"abstain": value["off_topic"]["abstention_rate"]}
                      for name, value in report["results"].items()}, indent=1))


if __name__ == "__main__":
    main()
