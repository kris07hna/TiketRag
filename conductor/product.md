# Product Definition — Enterprise Ticket Knowledge Graph & Q&A (TiketRag)

## Vision & Outcome
Build a **permission-aware, read-only Ticket Knowledge Graph and Question-Answering system**. Each ticket is parsed into a structured ticket tree (`Ticket` -> `Description`, `Fields`, `Comment`, `ReproductionStep`) with explicit inter-ticket relationships (`CLONE_FROM`, `CLONE_TO`, `SIMILAR_TO`, and field relations) and versioned passage embeddings.

A permitted user can ask a natural-language question and receive either:
- A **concise, grounded answer** with verifiable citations to accessible tickets and their specific source sections, or
- A **clear abstention/conflict statement** when evidence is missing, contradictory, stale, or unauthorized.

The graph and vector stores are **derived views** of the source ticket system, never the system of record.

## Pilot Scope (30-Working-Day Target)
- **Source Strategy (Day 1 Parallel Dev):** Start with **synthetic / JSON / CSV ticket fixtures** behind a clean connector interface so two developers can build Ingestion/Indexing and Query/Auth/Answer in parallel from Day 1, then swap in a real ticket platform connector after discovery.
- **In Scope:**
  - Idempotent ticket-tree ingestion, normalization, and field-level provenance.
  - Graph representation of intra-ticket trees and typed inter-ticket edges.
  - Local embedding generation and versioned vector retrieval benchmarked on target hardware.
  - Deterministic ID/filter parsing + schema-validated LLM intent/entity extraction.
  - Authorization-first hybrid retrieval (vector search + exact filters + bounded graph traversal).
  - Grounded answer generation with strict citation validation and abstention on insufficient/conflicting evidence.
  - Stage-wise evaluation suite (Stages 0–6 + Cross-cutting security/resilience) and privacy-conscious audit logging.
- **Explicitly Out of Scope for Pilot:**
  - Writing or commenting back to the source ticket system.
  - Autonomous agents, remediation, or LLM tool/DB-query execution.
  - Automatic promotion of inferred `SIMILAR_TO` links as source-authored facts.
  - Fine-tuning models on private ticket data.
  - Unbenchmarked CPU-only latency SLAs.

## Target Users & Roles
- **Support / Engineering User:** Searches prior incidents, root causes, and reproduction steps within their authorized tickets.
- **Knowledge Owner:** Validates schema mappings, relationship semantics, and answer quality.
- **Data / Platform Operator:** Operates ingestion queues, indexes, model serving, reconciliation, and backups.
- **Security / Privacy Reviewer:** Verifies ACL boundaries, prompt-injection controls, retention, and audit logs.
- **Product Owner:** Approves acceptance thresholds and pilot go/no-go gates.

## Non-Negotiable Release Gates
1. **Authorization Isolation:** Zero unauthorized ticket/section leakage across retrieval, graph traversal, caches, citations, and logs.
2. **Citation Integrity:** Zero fabricated ticket IDs or section references; every claim resolves to the retrieved evidence bundle.
3. **Read-Only & Tool-Free Model:** Retrieved ticket text is untrusted evidence, never instruction; the LLM has no DB credentials or write/tool access.
4. **Honest Performance:** Latency and concurrency targets are set from actual hardware benchmarks, never guessed.
