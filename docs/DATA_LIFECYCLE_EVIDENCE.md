# SasthoSetu data lifecycle evidence

## What judges can verify

Open `/docs` while the showcase is published. The Data catalog links to
`/api/v1/docs/data-catalog`, with JSON, CSV, JSONL and Parquet representations
of the same metadata. Each entry identifies the source, the repository
artifact, its scope, record count and SHA256 digest. The exports also state
the source owner, reuse status, freshness and what one record represents.
The endpoint reads four
allowlisted release files and returns metadata only. The showcase publication
window applies to all four formats. Parquet requires PyArrow, which the Render
image includes. Smaller deployments can serve the other three formats.

| Submission section | Evidence in this build |
| --- | --- |
| Data sources | Application PostgreSQL, public facility and hospital rosters, external APIs, public research datasets, authenticated patient uploads and labelled synthetic corpora. Public directories are third party sources. A direct clinical partner feed remains a pilot dependency. |
| Acquisition | Public roster import scripts, Python acquisition code, API pulls, optional constrained LLM extraction, consented browser microphone transcription when configured and CI tasks. The batch facility importer takes CSV or XLSX and generates candidate files for review. The product's patient upload flow accepts its supported files individually. |
| Parsing and cleaning | JSON, CSV, XLSX, PDF, Parquet, JSONL, HTML, images and audio appear in the documented pipelines. File acceptance, extraction and model inference are separate steps. Python, openpyxl, pypdf, Pillow and PyArrow parse or validate supported inputs. Pydantic validates API payloads. |
| Storage | PostgreSQL is the deployed relational store. SQLite is used for local development and tests. DuckDB builds a local analytics snapshot from the public catalog. Directory files and model artifacts are versioned separately. The production request limiter can use a database-backed counter. |
| Visualization | Leaflet maps, application dashboards and browser-rendered flow diagrams, tables and reports. Cite the tool visible in the product or a checked-in build file when naming a charting library. |
| Insights | Classical ML triage, image screening, curated reference selection, optional LLM normalization, deterministic safety rules, historical statistical surveillance and anomaly flags. The forecast and some surveillance inputs are sandbox or historical data. Image processing includes conventional feature extraction, whose use is distinct from training a deep model. |
| Pipelines | GitHub Actions runs evaluation and release checks. Python scripts handle acquisition, preparation and training. Render releases the passing revision. Documentation and operational pages refresh by request. |
| Distribution | FastAPI REST and consent-scoped FHIR; signed gateway callback for payments; administrator alert delivery when configured; showcase export and the catalog formats listed above. |
| Governance | Source links, release digests, provenance classifications, tests, consent controls, aggregate operational metrics and a separate clinician pilot protocol. |
| Public access | The canonical demo runs on Render. A tunnel selected on the form requires its own record of actual use, with its purpose, exposure window and access controls. |

## Local MCP data access

Run from the repository root in a dedicated Python environment with
`python -m pip install mcp==2.3.0`. Set the host command to that environment's
Python executable, arguments to `-m tools.data_catalog_mcp`, and working
directory to the repository root. The local server uses stdio and exposes
`list_datasets` and `dataset_provenance`. It reads release metadata through the
same catalog builder and has no application database connection. Its execution
requires a local checkout and filesystem access. The deployed public showcase
remains subject to its own publication settings.

### Release checks through MCP

With the MCP SDK and application Python dependencies installed, run
`python -m tools.mcp_release_audit` from the repository root. The Python MCP
client starts local stdio servers, discovers their tools and checks the
returned release evidence.

| MCP server used | Tool called | Purpose in the release check |
| --- | --- | --- |
| SasthoSetu Data Catalog | `dataset_provenance` | Reads the synthetic interview catalog entry for its expected case count. |
| SasthoSetu Evaluation Evidence | `interview_regression_summary` | Reads the aggregate synthetic results and verifies that every case passed and that the total matches the catalog. |
| SasthoSetu FHIR Interoperability | `deployed_fhir_capabilities` | Reads the live public FHIR CapabilityStatement, checks the R4 version and lists the advertised resource types. |
| SasthoSetu Reference Catalog | `search_medical_reference`, `get_source_provenance` | Searches approved public reference metadata using a topic and verifies the publisher URL for the returned source. |

The four-server audit ran on 14 December 2026. It matched all 112 synthetic
cases, resolved the leading dengue reference to its WHO source, and read FHIR
version 4.0.1 from Render with seven advertised resource types. All four
servers use local stdio. The FHIR server reads the fixed public HTTPS metadata
URL and requests no patient resources.

## Local analytics snapshot

In a separate Python environment install `duckdb==1.5.0`. From the repository
root run `python -m tools.data_catalog_warehouse sasthosetu-catalog.duckdb`.
The command refreshes its `dataset_catalog` table and `catalog_coverage` view.
Each row describes one source. Counts across individual datasets describe
different units, so the view counts dataset entries per category.

## Batch facility intake

Run `python ml/build_facility_seed.py --input public-facilities.xlsx --output-dir .tmp/facility-review`.
The same command accepts CSV. The first XLSX sheet or CSV header must contain
`name`, `kind`, `latitude` and `longitude`. The existing Bangladesh coordinate,
name and duplicate filters produce candidate hospital, pharmacy and
laboratory JSON. Review the generated data and the source's reuse terms before
publication. Custom inputs require a separate output directory. Capacity
values inferred by the seed builder are demo estimates.

## Format and direction

| Format | Intake or processing | Output |
| --- | --- | --- |
| JSON | API request validation and offline seed snapshots | REST, FHIR R4 and published catalog |
| CSV and XLSX | Offline facility review import | Candidate facility JSON from either format and public catalog CSV |
| JSONL and Parquet | Public catalog batches for downstream analytics | Publication-gated catalog exports |
| PDF | Supported document paths handle embedded text through pypdf | The browser can print the published showcase to PDF |
| HTML | Reviewed hospital directory pages can be parsed by the roster importer | Public pages and the showcase |
| Markdown | Repository documentation | Publication-gated showcase export |
| Images and audio | Category-specific image screening and the authenticated recording transcription API | Structured screening output or a transcript for review |

See the [source register](../data/real/SOURCES.md) and [batch facility importer](../ml/build_facility_seed.py).

## Claims that need separate proof

The screenshots select inbox ingestion, OCR, multiple storage engines,
multiple BI tools, named tunneling services and some advanced ML categories.
Only claim each one as implemented if a working code path, run result or
deployment record shows it. A PDF parser is evidence for embedded text
extraction. OCR would require a scanned page test. Research spreadsheet
ingestion and authenticated user uploads are demonstrable as distinct paths.

| Selected claim to review | Evidence boundary |
| --- | --- |
| Bulk CSV, XLSX and PDF upload | CSV and XLSX batch intake is available for public facility data through the review command. Patient document upload and PDF handling are separate features. A general web bulk upload interface is pending. |
| Email inbound parsing and OCR | Neither is demonstrated by the data catalog. Email notifications and embedded PDF text extraction establish different workflows. |
| XML, Markdown and video | Markdown is a docs export format. Video is presentation media. There is no demonstrated generic XML ingestion path. |
| NoSQL, vector DB, object storage, lakehouse, graph DB and external KV | A relational schema, filesystem artifacts, decision graphs and local or database-backed request limiting support the current build. External services for these six categories require a deployment and usage record. |
| Recharts, Chart.js, D3, Plotly, ECharts, Vega, Observable, Superset, Metabase, Grafana, Kibana, Streamlit and Dash | The checked-in map and product dashboards can be verified directly. The listed libraries and BI services need their own implementation evidence before reporting them as used. Mermaid requires a Mermaid-rendered artifact specifically. |
| Deep learning and clustering | Image screening and color feature extraction are distinct from demonstrating a deep model or a user segmentation pipeline. Verify the exact trained and served model for each claim. |
| ngrok, Cloudflare Tunnel, Tailscale Funnel, localtunnel, Pinggy, bore, zrok and Codespaces | Report each service only with a record of using it for this repo. The public Render link establishes managed deployment. |

Treat NoSQL, vector databases, object storage, hosted warehouses, lakehouses, graph
databases, external cache services, additional BI systems, partner feeds,
IoT, RSS ingestion and alternate document formats as options driven by a real
workflow. Adding another server requires a reason, a test and a data owner.
The catalog's Parquet export provides a portable batch analytics input.

The screenshot shows Data Lifecycle at 23/25 and Proof at 24/25. It does not
identify the missing checks. Present the tested data paths and the catalog as
project evidence. For Proof, use the working Render demo, Git commit and
passing Actions run, and verify the judge account through the normal login
flow. The submission screen reports that the deadline has passed. Confirm
with the organizer whether the form can accept further changes.
