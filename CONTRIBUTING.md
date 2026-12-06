# Collaboration Guide (2-Developer Workflow)

## 1. Enable Git Hooks (Required Once Per Clone)
Run the setup script to activate the Husky-style Git hooks in `.githooks/`:

```bash
./scripts/setup_hooks.sh
```

### Enforced Hook Rules
- **`pre-commit`:**
  - Blocks direct commits to `main` (use feature branches; override only via `ALLOW_MAIN_COMMIT=1`).
  - Blocks committing `.env` or key/certificate files.
  - Runs `ruff check` and `ruff format --check` on staged Python files.
- **`commit-msg`:**
  - Enforces Conventional Commits (`feat|fix|docs|chore|refactor|test|ci|conductor(<scope>): <summary>`).
- **`pre-push`:**
  - Runs `mypy src/` (strict) and `pytest` before pushing to remote.

## 2. Parallel Development Streams
- **Shared Contract (`src/tiketrag/schemas/` & `tests/fixtures/`):** Any change to shared Pydantic models requires review by both developers.
- **Stream A (`feat/ingest-*`):** Connectors (`FixtureConnector`, `PlaneConnector`), PostgreSQL outbox/DLQ, Neo4j graph writer, Qdrant vector indexer.
- **Stream B (`feat/query-*`):** `ACLContext` guardrails, `QueryParser`, `HybridRetriever`, `GroundedAnswerGenerator`, FastAPI endpoints.
