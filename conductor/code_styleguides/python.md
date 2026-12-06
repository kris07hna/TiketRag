# Python Code Style Guide — TiketRag

## Formatting & Linting
- Use `ruff` for formatting and linting (`ruff format`, `ruff check`). Line length: 100.
- Use `mypy` in strict mode for type checking on all `src/` modules.
- All public functions, classes, and Pydantic models must have type annotations and concise docstrings.

## Schema & Data Contracts (Pydantic v2)
- Define shared domain contracts (`TicketTree`, `QueryPlan`, `EvidenceBundle`, `AuditEvent`) in a central `schemas/` package.
- Validate all external inputs (ticket payloads, LLM JSON outputs, API requests) at boundaries with `model_validate`. Never pass unvalidated dicts across module boundaries.

## Database & Query Safety
- **No string concatenation in queries:** Always use parameterized Cypher (Neo4j) and parameterized SQL (PostgreSQL).
- Never pass raw LLM output into database queries or filter expressions.

## Error Handling & Logging
- Use explicit, typed exceptions for domain errors (e.g., `AuthorizationError`, `CitationValidationError`, `IngestionSchemaError`).
- Never log raw ticket bodies, comments, secrets, or unredacted user prompts in default info/debug logs.
