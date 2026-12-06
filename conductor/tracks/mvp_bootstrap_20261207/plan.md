# Implementation Plan: MVP Bootstrap (`mvp_bootstrap_20261207`)

> Follows `conductor/workflow.md`: TDD (failing tests before implementation), contract-first 2-developer split, `ruff` + `mypy` + `pytest` gates.

## Phase 1: Shared Contracts, Local Infra & Fixtures (Joint Gate)
- [x] Task: Initialize Python project with `uv` (`pyproject.toml`, `uv.lock`, `ruff`, `mypy`, `pytest`) and `docker-compose.yml` (`neo4j`, `qdrant`, `postgres`, `ollama`, `.env.example`).
  - [x] Create `pyproject.toml` with FastAPI, Pydantic v2, neo4j, qdrant-client, psycopg/SQLAlchemy, httpx, pytest, ruff, mypy.
  - [x] Create `docker-compose.yml` and `.env.example` for local pilot services.
- [x] Task: Define shared Pydantic v2 contracts in `src/tiketrag/schemas/` and sanitized fixtures in `tests/fixtures/`.
  - [x] Write schema validation tests for `TicketTree`, `ACLContext`, `QueryPlan`, `EvidenceBundle`, and `CitedAnswer`.
  - [x] Implement Pydantic models in `src/tiketrag/schemas/`.
  - [x] Create synthetic JSON/CSV ticket fixtures covering multi-project ACLs, comments, reproduction steps, and `CLONE_FROM`/`CLONE_TO` links.
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase 2: Stream A — Ingestion, Graph & Vector Indexing (Dev A)
- [x] Task: Implement `TicketSourceConnector` interface and JSON/CSV fixture connector.
  - [x] Write failing tests for fixture loading, malformed record handling, and idempotency keys (PRD I-01, I-02).
  - [x] Implement connector and normalization into `TicketTree`.
- [x] Task: Implement PostgreSQL outbox/job state and dead-letter queue (DLQ).
  - [x] Write failing tests for replay idempotency, retries, and poison-record DLQ routing (PRD I-03, I-07, I-08).
  - [x] Implement PostgreSQL schema, outbox repository, and DLQ handler.
- [x] Task: Implement Neo4j graph writer (parameterized Cypher only).
  - [x] Write failing tests for intra-ticket trees, typed inter-ticket edges, updates, and tombstones (PRD I-04, I-05, G-01, G-02).
  - [x] Implement Neo4j writer with parameterized Cypher templates.
- [x] Task: Implement Qdrant passage embedder & versioned vector indexer.
  - [x] Write failing tests for embedding generation, payload ACL metadata, versioned index idempotency, and deletion/revocation (PRD V-01, V-03, V-04, V-06, V-07).
  - [x] Implement Ollama/Sentence-Transformers embedder and Qdrant upsert/delete client.
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase 3: Stream B — Query, Auth, Grounded Q&A & Citations (Dev B)
- [x] Task: Implement `ACLContext` resolver and authorization-first guardrails.
  - [x] Write failing cross-user/cross-project ACL isolation tests (PRD R-05, R-06, X-01).
  - [x] Implement ACL filter builder for Qdrant payloads and parameterized Neo4j traversals.
- [x] Task: Implement deterministic ID/filter parser and schema-validated LLM intent/entity extractor.
  - [x] Write failing tests for exact ticket IDs, enumerated filters, ambiguity handling, and prompt-injection rejection (PRD E-01 through E-06).
  - [x] Implement deterministic regex/enum parser and Ollama structured extraction with Pydantic validation.
- [x] Task: Implement hybrid retrieval, bounded graph traversal, and `EvidenceBundle` assembly.
  - [x] Write failing tests for conjunctive filters, no-silent-broadening, cycle bounds, and deduplication (PRD G-07, R-01 through R-08).
  - [x] Implement hybrid retriever combining Qdrant + Neo4j traversal into a deduplicated `EvidenceBundle`.
- [x] Task: Implement grounded answer generator, deterministic citation validator, and FastAPI endpoints.
  - [x] Write failing tests for valid citations, fabricated-citation rejection, missing-evidence abstention, conflict reporting, and indirect prompt injection (PRD A-01 through A-06).
  - [x] Implement read-only Ollama answerer, citation validator, and FastAPI routes (`/health`, `/ingest`, `/query`, `/feedback`).
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase 4: End-to-End Integration & Pilot Readiness Gates
- [x] Task: Run end-to-end integration suite against Dockerized Neo4j + Qdrant + Postgres + Ollama.
  - [x] Verify full ingest -> query -> cited answer -> delete/revoke flow.
  - [x] Record baseline CPU/RAM latency metrics (p50/p95) on target hardware (PRD D-06, A-10).
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md)
