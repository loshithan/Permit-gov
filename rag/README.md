# BuildConnect regulatory RAG module

An independent Python package for ingesting source material, retrieving cited passages, and evaluating explicitly configured numerical/conditional rules. It does not create an ADK agent or depend on the BuildConnect application backend.

**No official regulation documents or production rule thresholds are included.** Add documents from official Sri Lankan authorities and have their metadata/rules reviewed before marking them verified. Similarity scores are retrieval signals, not proof of legal applicability or numerical compliance.

## Architecture

1. `ingestion.py` extracts PDF text page-by-page with PyMuPDF or reads UTF-8 text files (form-feed page separators are retained).
2. `chunking.py` groups clauses by regulation heading/number and only breaks oversized sections between numbered subclauses. Page ranges, headings, category assignments and review flags are retained.
3. `indexing.py` embeds chunks with Gemini and upserts them into a persistent ChromaDB collection. Each category assignment is independently filterable.
4. `retrieval.py` embeds the question, filters by category/authority/jurisdiction, excludes superseded sources, and returns passages plus provenance and verification status. Unverified or review-flagged passages do not count as sufficient confirmed evidence.
5. `rules.py` stores source-linked numeric and conditional clearance rules separately and evaluates them deterministically. Missing or invalid inputs are never coerced to zero; unverified rules are not evaluated as confirmed.
6. `adk_tool.py` exposes a plain Python callable suitable for registration as a Google ADK tool.

## Install

From this directory:

```powershell
uv sync --extra test
$env:GOOGLE_API_KEY = "your Gemini Developer API key"
```

Set `GOOGLE_API_KEY` for Gemini Developer API access. No Vertex AI configuration is required.

## Ingest and index

Create `data\manifest.json` as a JSON list of document entries. File paths are relative to the manifest:

```json
[
  {
    "document_id": "official-document-id",
    "file": "raw\\official-document.pdf",
    "document_title": "Title as published by the authority",
    "authority": "Publishing authority",
    "jurisdiction": "Applicable jurisdiction",
    "effective_date": null,
    "version": "publication/version identifier",
    "source_url": "https://official-source.example/document",
    "verification_status": "unverified",
    "category_rules": [],
    "review_pages": []
  }
]
```

`category_rules` maps official section-number ranges to one or more category enum values (`land_ownership_submission`, `zoning_site_access`, `building_categorization_clearance`, `density_far_coverage_setbacks`, `slope_geotechnical`, `architecture_structure`, `utilities_sanitation_environment`, `fire_traffic_external`). Only use verified section mappings. A document can be marked `verified` only when `verified_by` and `verified_on` are supplied. Table/figure pages needing manual validation belong in `review_pages`.

```powershell
uv run python -m buildconnect_rag.ingestion data\manifest.json data\chunks.jsonl
uv run python -m buildconnect_rag.indexing data\chunks.jsonl
```

PDFs without an extractable text layer fail loudly; OCR is intentionally outside this module. The chunk JSONL is a useful inspection point before embedding.

Set `BUILDCONNECT_RAG_DB_PATH` (default `.buildconnect-rag\chroma`) and optionally `BUILDCONNECT_RAG_COLLECTION` (default `buildconnect_regulations`) to configure persistent storage. The embedding model defaults to `gemini-embedding-001`.

## Retrieve evidence

```python
from buildconnect_rag import retrieve_regulatory_evidence

evidence = retrieve_regulatory_evidence(
    query="What evidence is required for land ownership?",
    category="land_ownership_submission",
    jurisdiction="Sri Lanka",
    authority=None,
    top_k=5,
)
```

The JSON-compatible response includes the original query, passages, relevance scores, document titles/IDs, authority, jurisdiction, category, section, page range, source URL, version, effective date, verification status, and an `insufficient_evidence` flag. Superseded documents are not returned. Configure a custom retriever with `configure_default_retriever(...)` for tests or application-specific wiring.

## Structured rule checks

Rules are stored independently from vector chunks in JSON at `BUILDCONNECT_RAG_RULES_PATH` (default `.buildconnect-rag\rules.json`). Create a `RuleRepository`, add Pydantic-validated `StructuredRule` records with their source title/URL/section/page/version and verification metadata, then call:

```python
from buildconnect_rag import RuleRepository, check_regulatory_rules

rules = RuleRepository(r"data\rules.json")
report = check_regulatory_rules(
    metrics={"building_height_m": 8.5},
    category="density_far_coverage_setbacks",
    jurisdiction="Sri Lanka",
    repository=rules,
)
```

Numeric rules support `gt`, `gte`, `lt`, `lte`, `eq`, and `range` operators for building height, floor area, number of floors, road width, setbacks, FAR, plot coverage, and room dimensions. Each range must explicitly configure whether each endpoint is inclusive. Conditional clearance rules use explicit deterministic predicates. The checker returns `pass`, `fail`, `missing`, `invalid_input`, `unverified`, `required`, or `not_required`, always with the source citation. It contains no built-in statutory values.

## Register with another developer's ADK agent

Import the callable and register it in the agent's tool list; the RAG module does not construct or own the agent:

```python
from google.adk.agents import LlmAgent
from buildconnect_rag import retrieve_building_regulations

agent = LlmAgent(
    name="permit_assistant",
    model=existing_model,
    instruction="Use the regulatory retrieval tool and cite its returned sources.",
    tools=[retrieve_building_regulations],
)
```

From the existing backend environment, install this package in editable mode with `uv add --editable ..\..\rag` (run from `permit-system\backend`). Then import `retrieve_building_regulations` in the main agent and include it in that agent's `tools` list. The tool accepts `question` and optional `application_context` containing `category`, `jurisdiction`, and `authority` filters. Do not send applicant identifiers or other unnecessary sensitive data.

## Tests and evaluation

```powershell
uv run pytest
```

Tests cover all eight categories using synthetic, explicitly unverified fixtures; they check expected source/section, provenance/filtering, Precision@K and Recall@K helpers, persistence, numerical comparison boundaries/opposite operators, ranges, missing/invalid inputs, clearance conditions, superseded filtering, and ADK tool argument forwarding. Synthetic fixtures are not regulatory advice and must never be copied into production rule data.
