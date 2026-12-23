"""The prompt library: every language-model prompt the code sends, and where
each submitted Prompt Library entry actually lives.

SasthoSetu sends exactly one prompt to a language model: the symptom
normaliser in ``app.ai.llm_extraction``. It is optional (it only runs when
``LLM_API_KEY`` is set), it can only add symptom identifiers from a fixed
list, and deterministic red-flag rules decide severity regardless of what it
returns.

The submission named six Prompt Library entries. Most of that behaviour is
implemented as deterministic code rather than as a prompt, and saying so is
more useful to a reviewer than a prompt file that nothing calls.
``SUBMITTED_ENTRIES`` records, for each entry, whether it is a live prompt,
deterministic code, or not implemented, and names the module and test that
back it. ``tests/test_prompt_library.py`` checks that every named module and
test exists and that the live prompt's digest matches its declared version.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from app.ai import llm_extraction


@dataclass(frozen=True)
class PromptRecord:
    id: str
    version: str
    sha256: str
    module: str
    purpose: str
    inputs: str
    output: str
    guardrails: tuple[str, ...]
    evaluated_by: tuple[str, ...]


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


PROMPTS: dict[str, PromptRecord] = {
    llm_extraction.PROMPT_ID: PromptRecord(
        id=llm_extraction.PROMPT_ID,
        version=llm_extraction.PROMPT_VERSION,
        sha256=_digest(llm_extraction.SYSTEM_PROMPT),
        module="app.ai.llm_extraction",
        purpose="Map a Bangla, Banglish, English or mixed symptom note onto the fixed symptom identifier list.",
        inputs="Patient note after redact_pii(); the allowed identifier vocabulary.",
        output='JSON: {"symptoms", "negated", "duration_days", "age", "qualifier"}',
        guardrails=(
            "Names, addresses, phone numbers, emails and ID numbers are masked before the call (redact_pii).",
            "Identifiers outside the vocabulary are discarded (_validated_symptoms).",
            "Decisive lexicon phrases override the model (_decisive_symptoms).",
            "Severity comes from deterministic red-flag rules; the prompt forbids diagnosis and advice.",
            "Any provider failure falls back to the rules-only extraction.",
        ),
        evaluated_by=("tests.test_llm_extraction", "tests.test_redaction_free_text", "tests.test_prompt_library"),
    ),
}


@dataclass(frozen=True)
class SubmittedEntry:
    name: str
    status: str  # "prompt", "deterministic", or "not_implemented"
    implementation: tuple[str, ...]
    evaluated_by: tuple[str, ...]
    note: str


SUBMITTED_ENTRIES: tuple[SubmittedEntry, ...] = (
    SubmittedEntry(
        "Bangla Healthcare Triage Safety", "prompt",
        ("app.ai.llm_extraction", "app.ai.safety"),
        ("tests.test_llm_extraction", "tests.test_ai_models"),
        "The symptom-normaliser prompt; severity itself is never delegated to it.",
    ),
    SubmittedEntry(
        "Retrieval Grounded Medical Response", "deterministic",
        ("app.ai.hybrid_retrieval", "app.modules.docs.approved_corpus", "app.ai.guidance_sources"),
        ("tests.test_hybrid_retrieval", "tests.test_guidance_sources"),
        "Answers are extractive passages with line citations; no model writes free-text medical advice.",
    ),
    SubmittedEntry(
        "Bangla Query Rewrite", "deterministic",
        ("app.ai.extraction",),
        ("tests.test_extraction_robustness",),
        "normalize() folds script, spelling and Banglish variants before lookup.",
    ),
    SubmittedEntry(
        "Care Pathway Graph Reasoning", "deterministic",
        ("app.ai.care_pathway_graph",),
        ("tests.test_guidance_sources",),
        "A rule graph with explicit edges, not model reasoning.",
    ),
    SubmittedEntry(
        "Healthcare AI Safety Reviewer", "not_implemented",
        (),
        (),
        "Safety review is done by the regression suites and the clinician pilot protocol, not by a reviewer prompt.",
    ),
    SubmittedEntry(
        "Data Source Provenance Review", "deterministic",
        ("app.modules.docs.data_catalog",),
        ("tests.test_data_catalog",),
        "Provenance comes from the data catalogue and the local MCP tool that reads it.",
    ),
)


def library_report() -> dict:
    """Serialisable summary for the API and the docs."""
    return {
        "prompts": [
            {**record.__dict__, "guardrails": list(record.guardrails), "evaluated_by": list(record.evaluated_by)}
            for record in PROMPTS.values()
        ],
        "submitted_entries": [
            {**entry.__dict__, "implementation": list(entry.implementation), "evaluated_by": list(entry.evaluated_by)}
            for entry in SUBMITTED_ENTRIES
        ],
    }
