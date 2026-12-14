# SasthoSetu judge evidence

## Live product

SasthoSetu helps people describe symptoms in Bangla, Banglish or English and
understand the next care step. The public showcase contains runnable synthetic
cases, including two cases that start with the same symptoms and take different
care routes based on the follow-up answer.

- [Open the judging showcase](https://sasthosetu.onrender.com/docs#judge)
- [Open the live data catalog](https://sasthosetu.onrender.com/api/v1/docs/data-catalog)
- [Inspect the deployed FHIR CapabilityStatement](https://sasthosetu.onrender.com/api/v1/fhir/metadata)
- [Review the deployed revision and CI checks](https://github.com/meherabmehu/SasthoSetu/actions/runs/49233093880)

## MCP code and usage

| Server | Code | Call used in the release audit |
| --- | --- | --- |
| SasthoSetu Data Catalog | [Source](../tools/data_catalog_mcp.py) | `dataset_provenance` reads the expected synthetic interview case count. |
| SasthoSetu Evaluation Evidence | [Source](../tools/evaluation_mcp.py) | `interview_regression_summary` reads the versioned aggregate evaluation. |
| SasthoSetu FHIR Interoperability | [Source](../tools/fhir_capability_mcp.py) | `deployed_fhir_capabilities` reads live public conformance metadata. |

From the repository root in a dedicated Python environment:

```sh
python -m pip install mcp==2.3.0
python -m tools.mcp_release_audit
```

The [audit client](../tools/mcp_release_audit.py) launches each server over
local stdio. It checks that the catalog count matches the evaluation and
that the deployed FHIR metadata reports version 4.0.1. On 14 December 2026,
the audit confirmed 112 passing synthetic cases and seven advertised FHIR
resource types. The FHIR server only requests the fixed public metadata URL.

## What the evidence covers

The [interview report](../backend/app/modules/docs/interview_evaluation.json)
contains synthetic software regression results. Voice cases use transcripts
and image cases exercise the intake and question flow. Independent clinical
review remains part of the [pilot protocol](CLINICAL_PILOT_PROTOCOL.md).

The [data lifecycle evidence](DATA_LIFECYCLE_EVIDENCE.md) explains the source
catalog, exports and public facility intake. The MCP server sources and
audit client are published on this evidence branch for reproducibility. The
public Render deployment runs the documented main-branch release.
