# AI-native safety architecture

SasthoSetu intentionally uses several AI techniques, but none may bypass the
deterministic emergency-safety layer.

```mermaid
flowchart LR
  I --> X[Deterministic lexicon extraction]
  I[Bangla / Banglish / English input]
  X --> R{Confirmed red flag?}
  R -->|Yes| U[Emergency handoff and approved references]
  R -->|No| L[Optional closed-vocabulary extraction and safety recheck]
  L -->|Red flag| U
  L -->|No red flag| M[Advisory ranking and care rules]
  M --> Q[Curated clinical source cards and next action]
```

- **LLM:** only maps free text to the existing symptom vocabulary. PII is
  redacted, provider hosts are allowlisted, and failures fall back to rules.
- **Graph:** the care pathway is a directed safety graph: input -> extraction
  -> red flags -> triage -> evidence -> clinician handoff. A later layer may
  never lower an emergency escalation made by an earlier safety node.
- **ML:** the trained triage classifier and research image models provide
  bounded support, confidence bands and low-confidence review prompts.
- **References:** triage selects curated WHO and other primary-source cards
  using symptom and safety triggers. The docs topic search combines exact
  keyword ranking with character similarity over approved source metadata.
  It also follows explicit links between related publications, such as the
  WHO dengue and arboviral references. These links support browsing and
  leave triage decisions to the existing safety path.

Every production claim must preserve this distinction: AI assists navigation
and screening; it does not autonomously diagnose or replace a clinician.

## Evaluate source selection

Run the public metadata fixtures from the repository root.

```sh
python ml/evaluate_guidance_search.py --output .tmp/guidance-search-evaluation.json
```

For a separate reference-review experiment, install `langgraph==1.3.3` in an
environment with the application dependencies, then run
`python -m tools.reference_review_graph "pet betha"`. The graph searches
the approved catalog, can try one lexicon-based fallback, and reports a
matching source or an empty result. The workflow runs locally with tracing
disabled and accepts public topics. Patient triage uses its own documented flow.
