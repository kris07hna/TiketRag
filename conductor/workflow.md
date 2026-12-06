# Development Workflow — TiketRag (2-Developer Parallel Setup)

## 1. Parallel Ownership & Contract-First Boundary
To allow two developers to code simultaneously with minimal merge conflicts:
- **Shared Contract (`schemas/` & `tests/fixtures/`):** Both developers agree on Pydantic models (`TicketTree`, `ACLContext`, `EvidenceBundle`) and sanitized JSON/CSV ticket fixtures before implementing downstream stages. Contract changes require a quick PR review by the other developer.
- **Stream A (Ingestion & Indexing):** Source connector interface, ticket-tree normalization, PostgreSQL outbox/DLQ, Neo4j graph writer, Qdrant embedding & indexing, reconciliation.
- **Stream B (Query, Auth & Answer):** Auth/ACL context resolution, deterministic + LLM entity/intent parser, hybrid retrieval (Qdrant + Neo4j), evidence bundle, grounded answer generator, citation validator, FastAPI endpoints.

## 2. Git Branching & Collaboration
- Protect `main`; never commit directly to `main`.
- Use short-lived feature branches: `feat/<stream>-<short-name>` or `fix/<short-name>` (e.g., `feat/ingest-ticket-tree`, `feat/query-citation-validator`).
- Rebase or merge `main` into your feature branch daily to keep diffs small.
- Keep `.gitignore` respected: never commit `.env`, IDE folders (`.vscode/`, `.idea/`), or local DB volumes. Always commit `uv.lock` when dependencies change.

## 3. Test-Driven Development (TDD) & Quality Gates
- **TDD Cycle:** Write failing tests first (mapping to PRD Stage 0–6 & X-series test IDs where applicable), implement the minimal code to pass, then refactor.
- **Coverage Target:** >= 80% unit/integration test coverage on `src/`.
- **Pre-Commit / Pre-PR Checks:**
  1. `ruff check .` and `ruff format --check .`
  2. `mypy src/`
  3. `pytest` (must pass 100% with zero skipped security/ACL tests)
- **Authorization Gate:** Any PR touching retrieval, graph traversal, caching, or citations must include an explicit ACL isolation test.
