"""Index an explicitly approved, access-controlled local evidence corpus."""

import hashlib
import json
from dataclasses import asdict, replace
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.ai.extraction import normalize
from app.modules.docs.project_evidence import _passages, _vectors


class ApprovedSource(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    status: Literal["approved"]
    title: str = Field(min_length=1, max_length=200)
    owner: str = Field(min_length=1, max_length=200)
    approval: str = Field(min_length=1, max_length=200)
    revision: str = Field(min_length=1, max_length=80)
    language: Literal["bn", "en", "mixed"]
    path: str = Field(min_length=1, max_length=260)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class CorpusManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sources: list[ApprovedSource] = Field(min_length=1, max_length=100)


def _bounded_read(path: Path, maximum: int) -> bytes:
    with path.open("rb") as file:
        payload = file.read(maximum + 1)
    if len(payload) > maximum:
        raise ValueError("Corpus input exceeds its size limit")
    return payload


class ApprovedCorpus:
    def __init__(self, manifest_path: Path):
        root = manifest_path.resolve().parent
        manifest = CorpusManifest.model_validate_json(_bounded_read(manifest_path, 128_000))
        self.sources = {source.id: source for source in manifest.sources}
        if len(self.sources) != len(manifest.sources):
            raise ValueError("Corpus source IDs must be unique")
        self.passages = []
        for source in self.sources.values():
            path = (root / source.path).resolve()
            if not path.is_relative_to(root) or path.suffix.lower() not in {".md", ".txt"}:
                raise ValueError("Sources must be Markdown or text files inside the manifest directory")
            payload = _bounded_read(path, 200_000)
            if hashlib.sha256(payload).hexdigest() != source.sha256:
                raise ValueError(f"Digest mismatch for source {source.id}")
            self.passages.extend(
                replace(row, path=source.id)
                for row in _passages(source.id, source.title, payload.decode("utf-8"))
            )
        if not self.passages or len(self.passages) > 10_000:
            raise ValueError("Corpus requires between 1 and 10,000 passages")
        self.index, _ = _vectors(self.passages)

    def search(self, query: str) -> dict:
        if not 2 <= len(query.strip()) <= 240:
            raise ValueError("Query must contain 2 to 240 characters")
        citations = []
        for hit in self.index.search(normalize(query), limit=3):
            row = self.passages[hit.index]
            source = self.sources[row.path]
            citations.append({
                **asdict(row),
                "id": row.citation_id,
                "source_id": source.id,
                "revision": source.revision,
                "source_sha256": source.sha256,
                "language": source.language,
                "owner": source.owner,
                "retrieval": {"method": "bm25+lsa+char-rrf", "bm25": round(hit.bm25, 4),
                              "char_similarity": round(hit.sparse, 4),
                              "dense_similarity": round(hit.dense, 4),
                              "term_coverage": round(hit.coverage, 4)},
            })
            del citations[-1]["path"]
        return {"status": "passages_found" if citations else "no_evidence", "citations": citations,
                "retrieval": {"method": "bm25+lsa+char-rrf", "passages": self.index.size,
                              "dense_dimensions": self.index.dense_dimensions}}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("query")
    args = parser.parse_args()
    print(json.dumps(ApprovedCorpus(args.manifest).search(args.query), ensure_ascii=True))
