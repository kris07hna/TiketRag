# TiketRag — Enterprise Ticket Knowledge Graph & Grounded Q&A

Permission-aware, read-only Ticket Knowledge Graph and Question-Answering system supporting **Plane (open-source Jira-like)** and **JSON/CSV ticket fixtures**.

## Architecture
- **Shared Contracts (`src/tiketrag/schemas/`):** Canonical Pydantic v2 models (`TicketTree`, `ACLContext`, `QueryPlan`, `EvidenceBundle`, `CitedAnswer`).
- **Stream A — Ingestion & Indexing (`src/tiketrag/ingestion/`):**
  - `FixtureConnector` (JSON/CSV) and `PlaneConnector` (Plane REST API v1).
  - `OutboxRepository` (PostgreSQL / In-Memory) for idempotent `(ticket_id, source_version)` processing, retries, and DLQ.
  - `Neo4jGraphWriter` (parameterized Cypher only) for intra-ticket trees and typed inter-ticket edges.
  - `QdrantVectorIndexer` + `OllamaEmbedder` for ACL-filtered, versioned passage vectors.
- **Stream B — Query, Auth & Grounded Q&A (`src/tiketrag/query/` & `src/tiketrag/api/`):**
  - Authorization-first `ACLContext` guardrails (`403` on missing groups; zero cross-group leakage).
  - Deterministic ID/filter/intent `QueryParser` with ambiguity detection.
  - `HybridRetriever` combining Qdrant vector search + bounded Neo4j graph traversal.
  - `GroundedAnswerGenerator` with read-only Ollama / deterministic fallback and fail-closed citation validation.
  - FastAPI REST API (`/health`, `/ingest/tickets`, `/ingest/plane`, `/query`, `/feedback`, `/audit`, `/status`) and privacy-conscious `AuditStore`.

## Quickstart

```bash
# 1. Start local backing services (Neo4j, Qdrant, PostgreSQL, Ollama)
cp .env.example .env
docker compose up -d

# 2. Install Python dependencies
uv sync --no-install-project

# 3. Run the API server (Swagger UI at http://localhost:8000/docs)
PYTHONPATH=src .venv/bin/uvicorn tiketrag.api.app:app --reload
```

## Verification Gates

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy src/
.venv/bin/pytest --cov=tiketrag
```
