"""Local hybrid passage retrieval: BM25, LSA dense vectors and rank fusion.

Everything here runs in-process with scikit-learn and NumPy. There is no
hosted embedding API and no vector database. The "dense" side is latent
semantic analysis: character n-gram TF-IDF reduced with truncated SVD and
L2-normalised, which gives fixed-width vectors that tolerate spelling
variation, Banglish romanisation and mixed script. That is a deliberate,
modest choice. It needs no model download, it is deterministic, and the
corpora it serves (approved guidance and project documentation) are small.

Three signals are combined:

* **BM25** (Okapi, k1=1.5, b=0.75) over word tokens keeps exact terms such as
  a medicine alias, a place name or a section title decisive.
* **Sparse character similarity** (cosine over the char n-gram TF-IDF)
  catches near-miss spellings.
* **LSA dense similarity** ranks passages that share vocabulary
  neighbourhoods even when the exact words differ.

The rankings are merged with reciprocal rank fusion (k=60), which needs no
score calibration between the signals. Abstention is decided separately and
conservatively: a passage can only be returned if enough of the query's words
occur in it or its character similarity clears a fixed floor. The dense
signal reorders evidence; it never makes an unrelated passage eligible, so a
query about something the corpus does not cover returns nothing.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize as l2_normalize

from app.ai.extraction import normalize

RRF_K = 60
BM25_K1 = 1.5
BM25_B = 0.75
SPARSE_FLOOR = 0.28
DENSE_DIMENSIONS = 128
FUSION_WEIGHTS = {"bm25": 3.0, "sparse": 1.0, "dense": 0.5}
_SPLIT = re.compile(r"[\s,;:.!?।|/\\()\[\]{}\"'`*_#<>=+~-]+")
STOP_WORDS = frozenset({
    "a", "an", "and", "in", "of", "the", "to", "with", "is", "are", "for", "on",
    "or", "by", "be", "as", "at", "it", "this", "that", "from",
    "ও", "এবং", "আর", "কি", "কী", "এর", "কে", "যে", "এই",
})


def tokens(text: str) -> list[str]:
    """Split normalised text on spaces and punctuation, keeping Bangla marks."""
    return [token for token in _SPLIT.split(normalize(text).lower()) if token]


def content_terms(text: str) -> set[str]:
    return {token for token in tokens(text) if token not in STOP_WORDS}


@dataclass(frozen=True)
class Hit:
    index: int
    fused: float
    bm25: float
    sparse: float
    dense: float
    coverage: float


class _BM25:
    def __init__(self, documents: list[list[str]]):
        self.size = len(documents)
        lengths = np.array([len(document) for document in documents], dtype=float)
        average = float(lengths.mean()) if self.size else 0.0
        self.norms = BM25_K1 * (1 - BM25_B + BM25_B * lengths / average) if average else lengths
        postings: dict[str, list[tuple[int, int]]] = {}
        for position, document in enumerate(documents):
            for term, frequency in Counter(document).items():
                postings.setdefault(term, []).append((position, frequency))
        self.postings = {
            term: (np.array([position for position, _ in rows]), np.array([count for _, count in rows], dtype=float))
            for term, rows in postings.items()
        }
        self.idf = {
            term: math.log(1 + (self.size - len(rows[0]) + 0.5) / (len(rows[0]) + 0.5))
            for term, rows in self.postings.items()
        }

    def scores(self, query: list[str]) -> np.ndarray:
        result = np.zeros(self.size)
        for term in set(query):
            if term not in self.postings:
                continue
            positions, frequency = self.postings[term]
            result[positions] += self.idf[term] * frequency * (BM25_K1 + 1) / (frequency + self.norms[positions])
        return result


def _ranks(scores: np.ndarray, eligible: np.ndarray) -> dict[int, int]:
    order = sorted(np.flatnonzero(eligible), key=lambda index: (-scores[index], index))
    return {int(index): rank for rank, index in enumerate(order, start=1)}


class HybridIndex:
    """Index a list of passage texts and search them with fused rankings."""

    def __init__(self, texts: list[str], *, dense_dimensions: int = DENSE_DIMENSIONS, seed: int = 20261223):
        if not texts:
            raise ValueError("A retrieval index needs at least one passage")
        normalised = [normalize(text) for text in texts]
        self._terms = [content_terms(text) for text in normalised]
        self._bm25 = _BM25([tokens(text) for text in normalised])
        self._sparse = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), lowercase=False, sublinear_tf=True)
        sparse = self._sparse.fit_transform(normalised)
        self._sparse_vectors = sparse
        width = min(dense_dimensions, sparse.shape[0] - 1, sparse.shape[1] - 1)
        if width >= 2:
            self._svd = TruncatedSVD(n_components=width, random_state=seed, algorithm="randomized", n_iter=7)
            self._dense_vectors = l2_normalize(self._svd.fit_transform(sparse))
        else:
            self._svd = None
            self._dense_vectors = None
        self.size = len(texts)

    @property
    def dense_dimensions(self) -> int:
        return 0 if self._svd is None else int(self._svd.n_components)

    def _signals(self, query: str):
        query = normalize(query)
        query_vector = self._sparse.transform([query])
        sparse = (self._sparse_vectors @ query_vector.T).toarray().ravel()
        if self._svd is not None:
            dense = self._dense_vectors @ l2_normalize(self._svd.transform(query_vector)).ravel()
        else:
            dense = sparse.copy()
        bm25 = self._bm25.scores(tokens(query))
        wanted = content_terms(query)
        coverage = np.array([
            len(wanted & terms) / len(wanted) if wanted else 0.0 for terms in self._terms
        ])
        return bm25, sparse, dense, coverage

    def search(self, query: str, limit: int = 3, *, mode: str = "hybrid",
               weights: dict[str, float] | None = None) -> list[Hit]:
        """Return up to ``limit`` passages, or nothing when none qualifies.

        ``mode`` exists for benchmarking: ``bm25``, ``sparse`` and ``dense``
        rank with one signal under the same abstention gate as ``hybrid``.
        """
        if not normalize(query).strip():
            return []
        bm25, sparse, dense, coverage = self._signals(query)
        eligible = ((coverage > 0) & (coverage * 2 >= 1)) | (sparse >= SPARSE_FLOOR)
        if not eligible.any():
            return []
        signals = {"bm25": bm25 + coverage, "sparse": sparse, "dense": dense}
        if mode == "hybrid":
            fused = np.zeros(self.size)
            for name, scores in signals.items():
                weight = (weights or FUSION_WEIGHTS)[name]
                for index, rank in _ranks(scores, eligible).items():
                    fused[index] += weight / (RRF_K + rank)
        elif mode in signals:
            fused = np.where(eligible, signals[mode], -np.inf)
        else:
            raise ValueError(f"Unknown retrieval mode {mode!r}")
        order = sorted(np.flatnonzero(eligible), key=lambda index: (-fused[index], index))[:limit]
        return [
            Hit(int(index), float(fused[index]), float(bm25[index]), float(sparse[index]),
                float(dense[index]), float(coverage[index]))
            for index in order
        ]
