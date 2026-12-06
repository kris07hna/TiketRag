# Specification: MVP Bootstrap (`mvp_bootstrap_20261207`)

## Overview
Deliver a contract-first, end-to-end vertical slice of the **Enterprise Ticket Knowledge Graph and Question Answering** system using **synthetic / JSON / CSV ticket fixtures**, enabling two developers to build **Stream A (Ingestion & Indexing)** and **Stream B (Query, Auth & Grounded Q&A)** simultaneously without blocking each other.

## Functional Requirements
1. **Shared Contracts & Fixtures (Day 1 Foundation):**
   - Canonical Pydantic v2 models in `schemas/`: `TicketTree`, `TicketNode` (`Description`, `Fields`, `Comment`, `ReproductionStep`), `TicketEdge` (`CLONE_FROM`, `CLONE_TO`, `SIMILAR_TO`, field relations), `ACLContext`, `QueryPlan`, `EvidenceBundle`, and `CitedAnswer`.
   - Sanitized synthetic JSON/CSV ticket fixtures with multi-tenant/project ACLs, comments, reproduction steps, and inter-ticket links.
2. **Stream A — Idempotent Ingestion & Dual-Store Indexing:**
   - Fixture connector behind a clean `TicketSourceConnector` interface.
   - Idempotent ticket-tree normalization and PostgreSQL outbox/job tracking (preventing Neo4j/Qdrant drift).
   - Neo4j graph writer using parameterized Cypher only (intra-ticket trees + typed inter-ticket edges).
   - Qdrant passage embedder & indexer (Ollama `nomic-embed-text` / Sentence Transformers) with `acl_scope`, `source_version`, and `embedding_model_version` payloads.
   - Support for updates, tombstones/deletions, and ACL revocation propagation.
3. **Stream B — Authorization-First Retrieval & Grounded Q&A:**
   - Caller `ACLContext` resolution enforced **before** any evidence reaches the LLM.
   - Deterministic ID & enumerated-filter parser + schema-validated LLM intent/entity extraction.
   - Hybrid retrieval combining Qdrant vector search, exact structured filters, and bounded Neo4j traversal.
   - Read-only, tool-free local LLM answer generation via Ollama with deterministic citation validation (`[<TICKET_ID> § <Section>]`) and explicit abstention/conflict reporting.
   - FastAPI REST endpoints (`/health`, `/ingest`, `/query`, `/feedback`) with OpenAPI/Swagger UI.

## Non-Functional Requirements
- **Zero Auth Leakage:** Unauthorized tickets/sections must never appear in results, graph neighbor expansions, caches, citations, or logs.
- **No LLM Query/Tool Execution:** The LLM never generates Cypher/SQL or invokes tools.
- **Code Quality:** `ruff`, strict `mypy`, and `pytest` (>= 80% coverage on `src/`).

## Acceptance Criteria
- `docker-compose up` brings up `neo4j`, `qdrant`, `postgres`, and `ollama`.
- Replaying the same fixture batch produces zero duplicate nodes, edges, or vectors.
- Querying with a restricted `ACLContext` returns zero unauthorized tickets/citations (verified by cross-user ACL tests).
- Querying with missing or contradictory evidence triggers abstention or conflict reporting instead of hallucination.
- Every claim in a generated answer passes deterministic citation validation against the retrieved `EvidenceBundle`.

## Out of Scope
- Live Jira/ServiceNow/GitHub API connectors (deferred until discovery).
- Custom frontend web UI (REST API + Swagger UI only for MVP).
- Production HA clustering, SSO IdP integration, or unbenchmarked CPU SLA guarantees.
