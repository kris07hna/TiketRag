# Technology Stack — TiketRag

> **Note:** Per `PRD_Ticket_Knowledge_Graph_QA.md`, local CPU latency and model quality are **benchmark targets**, not unverified SLAs. Final production stack decisions require passing the discovery and benchmark gates.

## Core Application
- **Language:** Python 3.12+
- **API & Validation:** FastAPI + Pydantic v2 (strict schema validation for Ticket Tree, Query Intent/Filters, ACL context, and Evidence Bundle)
- **Package Manager:** `uv` (`pyproject.toml` + committed `uv.lock` for deterministic 2-developer environments)

## Data & Storage Layer (Dockerized for Local Pilot)
- **Graph Store:** Neo4j (Community for local dev; Enterprise/approved equivalent evaluated for production HA/backup). Parameterized Cypher queries only—never LLM-generated.
- **Vector Store:** Qdrant (self-hosted Docker). Stores versioned passage vectors with payload metadata (`tenant`, `project`, `ticket_id`, `source_version`, `acl_scope`, `embedding_model_version`). Application authorization remains authoritative.
- **Metadata, Outbox & Audit Store:** PostgreSQL. Tracks transactional ingestion jobs/outbox state (preventing Neo4j/Qdrant drift), dead-letter queue, and privacy-conscious audit records.

## Local AI / ML (Benchmarked on Target Hardware)
- **Model Runtime:** Ollama (local evaluation runtime; production runtime selected after CPU/concurrency benchmark)
- **Embeddings:** `nomic-embed-text` / Sentence Transformers candidates (evaluated separately from the answer LLM)
- **Answer & Extraction LLM:** Small local model via Ollama, strictly read-only, tool-free, and schema-validated

## Observability & Quality
- **Telemetry:** OpenTelemetry + structured JSON logging (ticket bodies and raw prompts redacted by default)
- **Testing & Static Analysis:** `pytest`, `pytest-cov`, `ruff`, `mypy`
- **Local Infrastructure:** `docker-compose.yml` (`neo4j`, `qdrant`, `postgres`, `ollama`)
