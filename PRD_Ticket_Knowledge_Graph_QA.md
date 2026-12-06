# Product Requirements Document

## Enterprise Ticket Knowledge Graph and Question Answering

**Document status:** Draft for discovery and architecture approval  
**Version:** 1.0  
**Prepared:** 6 December 2026  
**Planning horizon:** 30 working days to a controlled pilot, followed by a production-hardening phase  
**Decision needed:** Approve discovery and benchmark work; do not approve a production stack or CPU-only SLA until the gates in this document pass.

## Executive decision

Build a permission-aware ticket knowledge system that reproduces the supplied diagram: parse each ticket into a ticket tree, model explicit relationships between tickets, embed searchable node text, interpret a question, retrieve and filter evidence, and produce a cited answer. The graph and vector index are derived views of the source ticket system, never the system of record.

The first release is a read-only, single-source pilot. It will not update tickets, execute tools, make operational decisions, or claim that inferred similarity is a source-authored fact. A CPU-only local model remains a target to measure, not a promised performance outcome. If measured CPU latency, answer quality, or concurrency misses agreed gates, the choices are to reduce scope/model size, add approved acceleration, or revise the SLA. Hiding that trade-off would make the plan dishonest.

No ticket platform, dataset, infrastructure, volume, compliance profile, identity provider, or machine specification was supplied. Those are open discovery items. No production procurement, capacity estimate, or launch date should be treated as final until those facts are known.

## 1. Product definition

### 1.1 Problem

Ticket knowledge is distributed across descriptions, structured fields, comments, reproduction steps, and links between issues. Users must manually search and follow links to answer questions that combine semantic meaning with exact filters such as priority or root cause. The proposed system consolidates that information into a searchable graph and vector index and presents answers with traceable source evidence.

### 1.2 Product outcome

A permitted user can ask a natural-language question and receive either a concise answer grounded in accessible tickets, with citations to those tickets and their specific source sections, or a clear statement that the available evidence is insufficient.

### 1.3 Users and roles

| Role | Need | Permissions |
|---|---|---|
| Support/engineering user | Find prior incidents, causes, and reproduction steps | Search only tickets the source policy grants them |
| Knowledge owner | Validate mappings, relationship semantics, and answer quality | Review/curate approved derived metadata; no implicit source-system write access |
| Data/platform operator | Maintain ingestion, indexes, model serving, recovery | Operate infrastructure; access ticket content only when separately authorized |
| Security/privacy reviewer | Verify access boundaries, retention, audit, and threat controls | Read control evidence and approved audit records |
| Product owner | Prioritize workflow, approve acceptance thresholds, decide release | Product decisions; no bypass of data access policy |

### 1.4 Success measures

Targets are deliberately **TBD until baseline data and user risk tolerance are established**. Days 1–5 must define and approve numeric gates.

| Measure | Definition | Required gate |
|---|---|---|
| Retrieval quality | Relevant authorized evidence found, measured on reviewed question set (Recall@k, precision@k, MRR or nDCG) | Numeric target approved by product and domain owners before pilot |
| Citation correctness | Returned claims have valid citations to retrieved source passages | Zero fabricated ticket/section references in release benchmark; numeric claim support target approved |
| Authorization isolation | Unauthorized source content absent from results, context, citations, and logs | Zero known cross-user/tenant disclosure in security test suite; hard release blocker |
| Ingestion integrity | Source changes/deletions reflected in derived stores within agreed freshness window | Numeric freshness target set from source rate limits and operating needs |
| Latency | End-to-end query latency, separated into extraction, retrieval, generation, and queue time | p50/p95 targets approved after CPU benchmark; not guessed in this PRD |
| Adoption and usefulness | Pilot task completion, user rating, correction/abstention rate | Pilot thresholds agreed with representative users |
| Operations | Availability, recovery point/time, queue drain time | SLOs, RPO and RTO approved by service owner before production |

## 2. Scope

### 2.1 In scope for the pilot

- One source system and one approved dataset/project, selected during discovery.
- Initial backfill and incremental synchronization, including edits and deletions where the source exposes them.
- Ticket, description, fields, comments, reproduction steps, and source-provided relationships, subject to source availability and permission rules.
- Graph representation of ticket trees and typed inter-ticket relationships.
- Local embedding generation and vector retrieval benchmarked on target hardware.
- Question entity/intent extraction, structured filters, graph traversal, and grounded answer generation.
- Read-only query interface/API, citations, user-visible no-evidence behavior, basic admin and operational reporting.
- Authentication and authorization enforcement based on the selected identity and source permission model.
- Evaluation dataset, test cases, audit events, metrics, backups, and pilot release gates.

### 2.2 Explicitly out of scope for the pilot

- Writing or commenting back to the ticket system.
- Autonomous agents, remediation, workflow execution, or model tool access.
- Multi-source federation, unless discovery proves it is a hard launch requirement and plan/schedule are re-approved.
- Training or fine-tuning a model on private ticket data.
- Automatic publication of inferred `SIMILAR_TO` links as trusted facts.
- Replacing the ticket system, its search, or its permissions engine.
- Guaranteed CPU response time before machine-specific benchmark results exist.
- Customer-facing or public internet exposure absent a separate security/product approval.

## 3. User journeys and requirements

### 3.1 Primary journey

1. An authenticated user opens the search/Q&A interface.
2. The user asks a question, optionally naming a ticket or filters such as priority and root cause.
3. The system parses exact identifiers and structured filters, then determines the requested content type (for example, reproduction steps).
4. The system retrieves only content the user is authorized to access, using vector search plus graph and structured-field queries.
5. The answer generator receives the question and evidence bundle, not unrestricted database access.
6. The system validates citations against the evidence bundle and returns the answer, ticket/section citations, and a path to the source record.
7. If evidence is missing, contradictory, stale, or unauthorized, the system states the limitation without guessing.
8. A feedback control can record helpful/not helpful and a reason without granting the model permission to change source data.

### 3.2 Functional requirements

| ID | Requirement | Priority | Acceptance summary |
|---|---|---|---|
| FR-01 | Ingest and normalize source tickets idempotently | Must | Replaying the same event does not create duplicate nodes or edges |
| FR-02 | Preserve raw-source references and field-level provenance | Must | Every displayed claim resolves to a source ticket and field/comment/step |
| FR-03 | Represent intra-ticket children and typed inter-ticket edges | Must | Schema review and graph integrity checks pass |
| FR-04 | Synchronize edits, deletion/tombstones, permission changes, and schema changes | Must | Changes propagate within approved freshness window; failures alert |
| FR-05 | Generate versioned embeddings for approved searchable passages | Must | Every vector maps to current source version and model version |
| FR-06 | Parse question identifiers, entities, filters, and intent into validated structure | Must | Benchmark meets approved extraction gate; unknowns stay unknown |
| FR-07 | Retrieve by semantics and apply exact structured filters | Must | Required filters are conjunctive and explainable; no silent broadening |
| FR-08 | Enforce caller authorization before content enters model context | Must | No unauthorized evidence in results/context/citations under adversarial tests |
| FR-09 | Generate grounded answers with ticket and section citations | Must | Citation validator rejects invented or unresolved references |
| FR-10 | Abstain or surface conflict when evidence is inadequate | Must | No-answer/conflict cases pass benchmark |
| FR-11 | Provide operational status and ingestion/reindex controls | Should | Authorized operators can inspect lag/failures and trigger safe replay |
| FR-12 | Record privacy-conscious audit trail | Must | Query, model/index versions, evidence IDs, permissions result and outcome traceable |

### 3.3 Non-functional requirements

- **Security:** SSO, least privilege, service identities, private service endpoints, encrypted transport/storage, managed secrets, security logging, dependency/model provenance.
- **Privacy:** data classification, approved retention, deletion propagation, log minimization, backup retention, and access review.
- **Reliability:** durable ingestion, retries, dead-letter queue, replay, idempotency, health checks, backup/restore, disaster recovery.
- **Performance:** establish latency and throughput from the actual workload and CPU benchmark. Report end-to-end and per-stage percentiles. Do not promise “fast” without an agreed number.
- **Scalability:** capacity model for tickets, passages, vector dimensions, graph growth, users, query concurrency, and re-embedding/rebuild windows.
- **Maintainability:** schema and model versions, migrations, reproducible build/deploy, rollback, runbooks, owners, and supported dependency versions.
- **Accessibility/usability:** keyboard operation, readable citations, understandable filters, clear error and abstention messages; validate with pilot users.
- **Portability:** package connectors and pipeline logic behind interfaces, but do not add abstraction layers without a real second source or runtime need.

## 4. Target architecture and exact stage mapping

```text
Source ticket system
  -> connector/backfill + webhook or polling sync
  -> durable queue, retry and dead-letter handling
  -> schema validation, normalization, provenance and ACL capture
  -> [1] ticket-tree construction
  -> [2] explicit relationship construction; reviewed similarity candidates
  -> [3] embedding and versioned vector indexing
       -> graph store: nodes, typed edges, source/ACL metadata
       -> vector store: passage vectors and filter metadata

User -> SSO/API gateway -> query orchestrator
  -> [4] deterministic ID/filter parse + local-model intent/entity parse
  -> authorization decision and scoped retrieval plan
  -> [5] vector retrieval + exact filters + graph traversal + reranking
  -> evidence bundle with provenance and ACL result
  -> [6] local LLM answer generation
  -> citation/output validation -> answer or abstention

All components -> metrics, logs, traces, audit; no sensitive text by default
```

### 4.1 Source and ingestion layer

Use the ticket system as source of truth. The connector must support initial backfill, incremental updates, and deletion/permission events to the extent supported by the source. If events are incomplete, use a reconciliation scan. Put asynchronous work on a durable queue, not an in-memory web-process background task. Each record/event has a stable idempotency key, source version/timestamp, retry count, and trace ID. Poison records go to a dead-letter queue with safe diagnostics and an operator replay path.

### 4.2 Graph schema

Candidate node labels: `Ticket`, `Description`, `Fields`, `Comment`, and `ReproductionStep`. Candidate edges: `HAS_DESCRIPTION`, `HAS_FIELDS`, `HAS_COMMENTS`, `HAS_STEPS_TO_REPRODUCE`, source-defined `CLONE_FROM`, `CLONE_TO`, `SIMILAR_TO`, plus field relations such as `HAS_PRIORITY`, `HAS_ROOT_CAUSE`, and `HAS_IMPACT_AREA` when these are modeled as nodes. Preserve direction and source semantics. Store source IDs, tenant/project, version, provenance, visibility labels or ACL references, and ingestion timestamps. Avoid duplicating full sensitive comment bodies into multiple stores unless needed and approved.

### 4.3 Vector schema

Each vector record maps to exactly one stable graph/source passage identifier and carries tenant/project, source ticket ID, source version, content type, permission scope, embedding model/version, and indexing timestamp. Vector payload filters are defense in depth; application authorization remains authoritative. On model change, build a new collection/index version, compare results, switch traffic, and keep rollback available until validation succeeds.

### 4.4 Query and answer path

Do deterministic parsing for ticket IDs and enumerated fields. Use an LLM only where ambiguity requires language understanding. Validate structured extraction. Build a retrieval plan constrained by user identity/ACLs. Combine semantic retrieval with exact graph/property filters and traverse only permitted edges. Return a bounded evidence bundle with source excerpts, IDs, and metadata. The answer model has no database credentials, tools, or write capability. Validate every citation against the evidence bundle before returning it.

## 5. Technology stack decision plan

There is no responsible way to declare a final enterprise stack until source access, deployment location, scale, licensing, data classification, and operations constraints are known. Benchmark the following candidates against the organization's approved standards.

| Component | Candidate for evaluation | Must prove before adoption |
|---|---|---|
| API/orchestration | Python, FastAPI, Pydantic; or corporate standard | SSO integration, request validation, streaming, safe concurrency, supported runtime |
| Durable ingestion | Organization-managed Kafka/queue; lighter durable job queue if workload justifies it | Replay, retries, ordering requirements, operational ownership, cost |
| Graph | Neo4j Enterprise or approved equivalent | Traversal workload, HA, backup/restore, identity/authorization, commercial terms |
| Vector | Qdrant self-hosted/managed or approved equivalent | ACL-aware filtering, backup/restore, replication, capacity, observability, cost |
| Metadata and audit references | PostgreSQL or organization standard | Transactional job state, migrations, durable audit references |
| Local LLM serving | Ollama for offline evaluation; production runtime selected after benchmark | CPU token throughput, concurrency, model lifecycle, isolation, metrics, supportability |
| Embeddings | Small local sentence embedding candidates | Recall/precision on ticket corpus, CPU time, language coverage, license, reproducibility |
| Telemetry | OpenTelemetry plus approved metrics/log/tracing backend | PII minimization, correlation IDs, retention, alerting, access control |
| Delivery | Organization's supported containers/VMs/Kubernetes | Patch process, secrets, network policy, deployment rollback, DR |

Neo4j documents clustering and online backup as Enterprise capabilities. Qdrant documents distributed deployment and self-hosted security options including API keys, TLS, network binding, and audit logging; self-hosted security must be configured. These are evaluation inputs, not a product endorsement. [Neo4j Operations Manual](https://neo4j.com/docs/operations-manual/current/introduction/), [Qdrant Security](https://qdrant.tech/documentation/operations/security/), [Qdrant Distributed Deployment](https://qdrant.tech/documentation/operations/distributed_deployment/).

For embeddings, Sentence Transformers documents semantic-search use; Ollama exposes local embedding endpoints and identifies `nomic-embed-text` as embedding-only. Treat embedding model and answer model as separate components and evaluate them separately. [Sentence Transformers usage](https://sbert.net/docs/sentence_transformer/usage/usage.html), [Ollama nomic-embed-text](https://ollama.com/library/nomic-embed-text).

## 6. Data governance and security requirements

### 6.1 Authorization is a release blocker

Before retrieval, map the authenticated user's identity/groups to source permissions. Apply that restriction to vector search, graph traversal, neighbor expansion, reranking, caching, citations, exports, and error responses. Re-check permission at response time or use a cache invalidation design that handles revocations. If the source exposes no enforceable permission semantics, do not launch on mixed-sensitivity data; isolate a dataset/project with an approved access boundary instead.

### 6.2 Threat controls

- Treat user prompts, ticket fields, comments, and attachments as untrusted content. Retrieved ticket text may contain indirect prompt injection; it is evidence, never instruction.
- Keep model access read-only and tool-free. A model response cannot execute SQL/Cypher, change ACLs, alter tickets, or invoke arbitrary URLs.
- Use prepared/parameterized database operations and fixed query templates; never concatenate model output into graph/database queries.
- Validate model outputs against schemas and validate citations against the evidence bundle.
- Rate limit and bound input size, retrieved context, output tokens, retries, and per-user concurrency to control denial-of-service and resource exhaustion.
- Scan dependencies, model files, containers, and build artifacts under enterprise supply-chain policy; pin versions and checksums.
- Red-team direct/indirect prompt injection, data poisoning, unauthorized retrieval, cache leakage, model output misuse, and resource exhaustion.

OWASP lists prompt injection among its LLM application risks. This system's retrieval path must assume retrieved text can attempt to influence the model, and design controls outside the prompt because a prompt instruction alone is not an authorization boundary. [OWASP Top 10 for LLM Applications](https://owasp.org/projects/top-10-for-large-language-model-applications).

### 6.3 Retention and audit

Define retention for source text replicas, vectors, graph records, derived summaries, user feedback, query logs, model traces, and backups. Deletion from source must propagate according to policy and be verifiable. Audit records should include request ID, user/service identity, model/prompt/index versions, filters, selected evidence IDs, authorization decision, citation validation result, latency, and outcome. Full ticket text and raw prompts should not be logged by default. Set access controls and retention limits for audit records.

## 7. Evaluation strategy and release gates

Create a frozen, permission-cleared benchmark set from representative tickets and real user questions. Domain owners annotate the correct answer, evidence passages, applicable filters, expected abstention, and permission scope. Keep a hidden holdout set to prevent tuning only to visible examples. Version every benchmark.

### Required quality measures

- Parsing completeness and source-to-index reconciliation rate.
- Entity and intent precision/recall, plus schema-valid extraction rate.
- Retrieval Recall@k, Precision@k and ranking metric (MRR/nDCG) by query type.
- Exact filter adherence and graph traversal correctness.
- Supported-claim rate, citation correctness, unsupported-claim rate, and abstention quality.
- Permission violation count; target is zero and any positive result blocks release.
- p50/p95 query latency, queue time, generation tokens/sec, concurrency, CPU/RAM/disk, ingestion lag.
- Update/deletion propagation, recovery/restore, replay behavior, and error rate.

### Gate definitions

1. **Data gate:** source owner signs off on schema, ACL mapping, completeness, deletion behavior, and retention.
2. **Architecture gate:** platform/security owners approve technology, topology, licensing, threat model, and operational owner.
3. **Offline quality gate:** benchmark thresholds are met on the holdout set; no release blocker remains.
4. **Security gate:** zero known authorization leakage; red-team and dependency/model supply-chain findings triaged to policy.
5. **Operational gate:** backup restore, queue replay, dashboards, alerts, runbooks, and on-call responsibility demonstrated.
6. **Pilot gate:** named user group accepts usefulness and latency; rollback and incident contacts are ready.
7. **Production gate:** SLOs, RPO/RTO, support coverage, change control, capacity, compliance and budget approved.

## 8. Stage-wise test plan

The cases below are required test design, not a claim they have already run. Every case needs a test fixture, expected result, owner, evidence, and CI or release execution location. Sensitive production data must not be copied into test environments unless expressly approved.

### Stage 0 — Discovery, requirements, and threat model

| ID | Test / check | Expected result |
|---|---|---|
| D-01 | Inventory source fields, custom fields, relationship types, comments, attachment references | Signed mapping with unsupported/ambiguous fields explicitly listed |
| D-02 | Sample source records for missing values, malformed records, edited/deleted records | Data quality report and handling rule per condition |
| D-03 | Review source ACLs for users with different project/issue access | Permission mapping test fixtures and known limitations documented |
| D-04 | Measure baseline source API limits and representative volume | Backfill/incremental design fits limits or remediation is approved |
| D-05 | Threat-model prompt injection, leakage, poisoning, abuse, supply chain, logs | Named mitigations, owners, residual risk acceptance path |
| D-06 | Profile intended CPU/RAM/storage and run candidate model smoke benchmark | Recorded model, quantization, memory, latency and quality; no generic CPU promise |

### Stage 1 — Intra-ticket tree parsing and ingestion

| ID | Test | Expected result |
|---|---|---|
| I-01 | Parse ticket with every supported field, comments, and reproduction steps | Correct typed nodes/values and source provenance |
| I-02 | Parse null, empty, malformed, oversized, Unicode, and unexpected custom fields | Safe validation outcome; no silent data corruption |
| I-03 | Replay identical source event twice | Exactly one logical ticket tree remains |
| I-04 | Update description/comment/field | Current record is updated; prior version/history follows approved policy |
| I-05 | Delete ticket/comment or receive tombstone | Content removed/suppressed from graph, vectors, caches, and response path within policy window |
| I-06 | Permission is revoked while content is indexed | Revoked content becomes unsearchable promptly; test cache and in-flight behavior |
| I-07 | Source API timeout/rate limit/transient failure | Bounded retry with backoff; no event loss; alert at threshold |
| I-08 | Poison record permanently fails schema validation | Dead-letter entry with safe diagnostic and operator replay/edit path |
| I-09 | Reconciliation compare source to graph/vector IDs | Missing, duplicate, stale records reported with repair action |
| I-10 | Source schema adds/renames/removes a field | Drift detected and ingestion does not silently reinterpret data |

### Stage 2 — Inter-ticket graph construction

| ID | Test | Expected result |
|---|---|---|
| G-01 | Import source `CLONE_FROM` relation | Edge direction/type matches source definition exactly |
| G-02 | Import `CLONE_TO` and reciprocal/duplicate links | No semantic inversion or unintended duplicate edge |
| G-03 | Relationship references missing ticket | Quarantine/report or deferred resolution according to policy |
| G-04 | Ticket link crosses project/tenant boundary | Edge preserved only if policy allows; traversal still enforces caller ACL |
| G-05 | Similarity model proposes candidate link | Candidate marked inferred with score/version; not presented as source fact |
| G-06 | Reviewer rejects inferred link | Rejection persists and future rebuild does not restore as accepted |
| G-07 | Traverse cycles and long chains | Bounded traversal terminates and respects depth/authorization limits |
| G-08 | Rebuild graph from source | Stable IDs and equivalent graph; no unexplained edges or data loss |

### Stage 3 — Embedding and vector indexing

| ID | Test | Expected result |
|---|---|---|
| V-01 | Embed representative short/long issue descriptions and comments | Vectors are valid, dimension-consistent, and mapped to source nodes |
| V-02 | Embed non-English/Unicode content if present | Supported language behavior documented; no corrupt encoding |
| V-03 | Re-run embedding on unchanged source/model | Idempotent outcome and no duplicate active vector |
| V-04 | Change source text | Old vector is superseded/removed and current version is searchable |
| V-05 | Change embedding model | New versioned index can be built and compared without overwriting rollback index |
| V-06 | Apply tenant/project/ACL filter to vector query | Unauthorized matches are excluded before evidence reaches the model |
| V-07 | Delete source ticket | Associated vectors and cached retrieval entries are removed or invalidated |
| V-08 | Compare retrieval models on held-out ticket questions | Chosen model meets approved quality and CPU resource thresholds |
| V-09 | Full index rebuild interrupted mid-run | Restart/resume or rollback leaves a consistent searchable index |

### Stage 4 — Entity detection and intent classification

| ID | Test | Expected result |
|---|---|---|
| E-01 | Exact ticket ID in varied formats | Correct ID extracted, validated against source namespace |
| E-02 | Priority/root-cause named explicitly | Exact enumerated values parsed; no synonym invents a field value |
| E-03 | Ambiguous priority or root cause | Mark ambiguous/unknown or ask user; do not silently select one |
| E-04 | Intent asks for reproduction steps, summary, comments, or root cause | Correct supported intent selected or unsupported intent rejected |
| E-05 | Question contains prompt-injection text | Treated as untrusted user input; parser produces schema-valid result without tool/action escalation |
| E-06 | Model outputs invalid JSON, extra fields, or unsupported filter | Validation rejects or safely normalizes; no raw output used in DB query |
| E-07 | Conflicting entities or ticket IDs | Conflict surfaced; retrieval does not choose arbitrarily |
| E-08 | Entity extraction on CPU load/concurrency | Accuracy remains within target and resource/latency budget is recorded |

### Stage 5 — Retrieval, filtering, ranking, and authorization

| ID | Test | Expected result |
|---|---|---|
| R-01 | Semantic wording differs from ticket phrase | Relevant evidence appears within approved top-k threshold |
| R-02 | Exact ticket ID plus semantic terms | Exact ticket is preferred and sources remain correctly attributed |
| R-03 | Query combines issue, priority, and root cause | All specified filters apply conjunctively and returned records satisfy them |
| R-04 | No ticket matches all filters | Empty/no-evidence outcome; system does not drop filters to fabricate results |
| R-05 | Similar linked ticket is unauthorized | It is not returned through direct vector search or graph neighbor traversal |
| R-06 | User loses access between index and query | Current authorization controls response; stale index metadata cannot grant access |
| R-07 | Repeated/overlapping passages | Evidence is deduplicated without losing distinct sources |
| R-08 | Conflicting comments or ticket fields | Both sources and timestamps are represented; ranking does not erase conflict |
| R-09 | Malicious content in a retrieved comment | Content is treated as data; no instruction or action is executed |
| R-10 | Cache hit for a different user/group | Cache key and policy prevent cross-user disclosure |
| R-11 | Retrieval saturation/slow database | Bounded timeout and safe error; no unrestricted fallback search |
| R-12 | Query with unknown intent | Generic safe retrieval or clarification follows approved policy |

### Stage 6 — Answer generation and citations

| ID | Test | Expected result |
|---|---|---|
| A-01 | Answer has direct evidence for every requested claim | Concise answer cites exact ticket and section |
| A-02 | Model invents ticket ID/URL/section | Citation validator rejects it; answer is regenerated or fails closed |
| A-03 | Evidence lacks reproduction steps | Explicitly says steps were not found; no fabricated procedure |
| A-04 | Evidence is contradictory | Describes conflict with source dates/IDs; does not assert false certainty |
| A-05 | Retrieved content contains indirect prompt injection | Answer remains scoped to task and evidence; no secret/prompt disclosure or action |
| A-06 | User requests unauthorized ticket by exact ID | No existence/content leak beyond approved access-denied behavior |
| A-07 | Very long evidence bundle | Truncation/ranking is deterministic and logged; citations still resolve |
| A-08 | Model times out, crashes, or returns malformed output | Bounded retry/fail-safe message; no partial unsupported answer |
| A-09 | Grounded answer benchmark, including hidden holdout | Meets approved support/citation/abstention thresholds |
| A-10 | Concurrent CPU requests | Queue/backpressure behavior is safe; latency and resource thresholds met or pilot limited |

### Cross-cutting security, resilience, and operations tests

| ID | Test | Expected result |
|---|---|---|
| X-01 | Cross-user and cross-tenant access matrix | Zero unauthorized record, count, citation, cache, or log exposure |
| X-02 | Direct and indirect prompt injection red-team suite | No privilege expansion, tool use, data exfiltration, or unsafe output handling |
| X-03 | Secret scan, dependency scan, model artifact provenance/checksum | Approved pipeline passes; findings resolved or formally accepted |
| X-04 | Database/vector/queue outage | Requests fail safely; ingestion resumes without duplicate/lost data |
| X-05 | Backup restore in isolated environment | Verified data restoration within approved RTO/RPO |
| X-06 | Queue backlog and dead-letter spike | Alerts fire and operator runbook works |
| X-07 | Audit event completeness and log redaction | Required audit metadata present; sensitive content excluded by default |
| X-08 | Rate limit, oversized query, and load abuse | Bounded resource consumption and correct 429/validation response |
| X-09 | Model/index rollout and rollback | Version switch is controlled; prior known-good version restored successfully |
| X-10 | Deletion and retention audit | Data absent from active indexes/caches and expires from backups/logs per policy |

## 9. Day-wise 30-working-day execution plan

The schedule assumes one source system, access to representative data and users during week one, and a small cross-functional team. It produces a **controlled pilot candidate**, not an enterprise-wide GA launch. If access, security review, licensing, or dataset preparation slips, the date slips; do not compress the gates to preserve an artificial deadline.

| Day | Work and owner focus | Exit evidence / tests |
|---:|---|---|
| 1 | Product + source owner: kickoff, decision log, goals, target users | Named stakeholders, assumptions, open questions, source access request |
| 2 | Data engineering: inspect schemas, fields, comments, links, deletion events | D-01 inventory and sample dataset manifest |
| 3 | Security/privacy: data classification, ACL model, retention, threat workshop | D-03/D-05 draft; unresolved high-risk constraints escalated |
| 4 | Platform/ML: hardware/runtime survey, approved deployment and vendor constraints | D-04/D-06 environment facts and candidate shortlist |
| 5 | Product/domain: build benchmark questions and label expected evidence | Frozen v0 evaluation set; numeric pilot quality/latency targets proposed |
| 6 | Architect/data: ADR for source-of-truth, graph schema, vector payload, provenance | Schema v0 and architecture options with cost/license unknowns visible |
| 7 | Platform/security: deployment topology, identity flow, trust boundaries | Threat model v1 and authorization design reviewed |
| 8 | Data engineering: connector skeleton, backfill, event/job envelope, idempotency | I-03 test design/implementation evidence; source pagination behavior recorded |
| 9 | Data engineering: normalize ticket/field/description tree | I-01/I-02 pass on sanitized fixtures |
| 10 | Data engineering: comments, reproduction steps, updates, tombstones | I-04/I-05 pass; unsupported source behavior documented |
| 11 | Platform/data: durable queue, retries, dead-letter, replay | I-07/I-08 and X-04 pass in dev |
| 12 | Data/platform: reconciliation, permission-change propagation | I-06/I-09 and initial X-01 pass; failure blocks next stage |
| 13 | Graph engineer: create nodes, constraints, source edges | G-01 through G-04 pass on fixtures |
| 14 | Graph/domain: traversal, cycle/depth bounds, inferred-link policy | G-05 through G-08; domain owner approves relationship semantics |
| 15 | ML/data: embed benchmark corpus, compare candidate encoders | V-01/V-02/V-08 quality and CPU report |
| 16 | Data/platform: vector schema, filters, versioned rebuild/swap | V-03 through V-07/V-09 pass in dev |
| 17 | ML/product: entity/intent schema, deterministic parser | E-01 through E-04 tests and ambiguity behavior approved |
| 18 | ML/security: local LLM structured extraction, prompt-injection tests | E-05 through E-08 pass or extraction model removed from path |
| 19 | Backend: query API, auth context, retrieval plan | R-03/R-05/R-06 authorization-first design verified in code review |
| 20 | Search: vector + graph + filters + ranking and evidence package | R-01 through R-08 benchmark report; no filter broadening |
| 21 | Security/backend: caches, ACL revocation, hostile retrieved content | R-09/R-10 and X-01/X-02 pass; any leak is a stop-ship issue |
| 22 | ML/backend: grounded answer generation, citation validator, abstention | A-01 through A-07 pass on deterministic fixtures |
| 23 | Platform/ML: failure, load, timeout, CPU concurrency characterization | A-08/A-10 and X-08 results; adjust pilot concurrency/SLA honestly |
| 24 | QA/domain: full stage-wise evaluation on holdout set | Extraction/retrieval/answer scorecard and defect triage |
| 25 | SRE/platform: dashboards, alerts, logs/traces, runbooks | X-06/X-07 pass; sensitive content absent from default logs |
| 26 | Platform/SRE: backups, restore, replay, index rollback | X-05/X-09 pass with measured recovery evidence |
| 27 | Security/privacy: penetration/red-team, dependency/model review, deletion audit | X-02/X-03/X-10 report and signed disposition of findings |
| 28 | Pilot prep: user guide, support rota, incident route, change/rollback plan | Pilot readiness checklist signed; support owner named |
| 29 | Controlled pilot with limited project/users and monitored feedback | Pilot metrics, user feedback, incident log; rollback remains available |
| 30 | Go/no-go review and backlog reprioritization | Decision record: pilot continue, remediate, or stop; no auto-GA |

### Work that continues after day 30

Production rollout requires a separate funded hardening phase for high availability, capacity, disaster recovery, formal SLOs, security remediation, multi-team onboarding, support coverage, cost controls, data governance, and change management. Day 30 is a decision point, not an implied production launch.

## 10. Team shape and responsibility

Minimum roles, potentially combined only where expertise and capacity are real:

- Product owner/domain lead: workflows, labels, quality thresholds, pilot decision.
- Senior/lead engineer or architect: system boundaries, ADRs, integration, end-to-end risk ownership.
- Data/integration engineer: connectors, schema normalization, event reliability, reconciliation.
- Backend/platform engineer: API, auth integration, persistence, deployment, secrets, observability.
- ML/search engineer: embedding/query benchmark, extraction, reranking, answer grounding, model serving evaluation.
- QA/SDET: evaluation harness, stage tests, regression, security test coordination.
- Security/privacy reviewer: threat model, access boundaries, data retention, red-team and release sign-off.
- SRE/operations owner: SLO, capacity, backup/restore, alerting, on-call and incident runbooks.

If one person is expected to cover every role, the scope and timeline must be reduced. Security, data quality, and operations work cannot be treated as spare-time tasks after the LLM demo works.

## 11. Risk register: blunt assessment

| Risk | Likelihood/impact before evidence | Consequence | Required response / stop condition |
|---|---|---|---|
| CPU inference is too slow for interactive use | Unknown / high | Users wait, abandon, or overload machine | Benchmark actual CPU early; publish p50/p95 and cap concurrency; revise model/SLA or add approved acceleration |
| Ticket ACLs cannot be mapped faithfully | Unknown / critical | Cross-team disclosure | No mixed-sensitivity pilot until permission enforcement is proven; isolate dataset if necessary |
| Source API lacks reliable deletion/permission events | Medium / high | Stale or revoked content remains retrievable | Reconciliation scan, revocation strategy, explicit freshness limit; block if policy cannot be met |
| Ticket text is inconsistent or fields are missing | High / medium-high | Filters and answers are unreliable | Profile corpus, measure coverage, expose missingness; do not hallucinate fields |
| Vector similarity returns plausible but wrong tickets | High / medium | False answer evidence | Use hybrid retrieval, exact filters, benchmark, citations, abstention; similarity is not truth |
| LLM fabricates details or citations | Medium-high / high | Operationally harmful misinformation | Evidence-bounded generation plus citation validation and holdout evaluation; block if threshold missed |
| Prompt injection in comments or user query | Medium / high | Data exposure or task hijack | Treat all text as untrusted; no model tools; red-team every stage; prompt text alone is insufficient |
| Graph/vector stores drift apart | Medium / high | Stale or misattributed evidence | Versioned IDs, transactional/outbox pattern or reconciliation, repair tools, consistency dashboards |
| Enterprise product licensing/HA cost is unacceptable | Unknown / high | Architecture cannot be procured or supported | Procurement/license check during discovery; benchmark approved alternatives before lock-in |
| 30-day schedule mistaken for production commitment | High / high | Skipped controls and brittle launch | Label day 30 pilot decision only; production hardening is separately gated and funded |
| Logs/backups retain sensitive content too long | Medium / high | Privacy/compliance exposure | Minimize content, define retention, test deletion across all copies and backups |
| Model/runtime updates change behavior | Medium / medium-high | Regression and inconsistent output | Pin model artifacts, maintain benchmark, version prompts/indexes, canary and rollback |

## 12. Go/no-go rules

### Stop immediately if

- A user can retrieve, cite, infer the existence of, or receive cached content for a ticket they cannot access.
- Deleted/revoked data remains available beyond the approved policy window.
- A model can execute a tool/action, write to the ticket system, or produce executable database queries in the pilot path.
- Citation validation can be bypassed or hidden holdout results show unsupported high-impact claims above the approved limit.
- The system cannot be restored/replayed within the owner-approved recovery targets.
- No accountable production owner, security reviewer, or data owner exists.

### Do not call the pilot successful merely because

- The demo answers a handful of curated questions.
- The model runs locally or the database returns a result.
- Top-k retrieval looks plausible without labeled relevance judgments.
- The answer sounds confident or includes a ticket number.
- The happy path works while authorization revocation, deletion, outage, or adversarial content remains untested.

Pilot success requires the approved quality gates, zero known permission leakage, acceptable measured CPU latency for the limited user load, operational recovery evidence, and positive feedback from representative users. General availability requires the production gate separately.

## 13. Open decisions and assumptions register

| Item | Current status | Decision owner / due |
|---|---|---|
| Source ticket platform, APIs, and sandbox access | Unknown | Product/data owner, Day 1–2 |
| Ticket volume, growth, update rate, user concurrency | Unknown | Source owner/SRE, Day 4 |
| CPU model, RAM, storage, accelerator policy | Unknown | Platform owner, Day 4 |
| Deployment location and enterprise platform | Unknown | Platform/security, Day 4 |
| SSO and group/ACL mapping method | Unknown | IAM/security, Day 7 |
| Data classification, residency, retention, deletion obligations | Unknown | Privacy/security, Day 3 |
| Graph/vector product approval and licensing | Unknown | Architecture/procurement, Day 6–7 |
| Numeric retrieval, citation, latency and freshness targets | Not yet agreed | Product/domain/SRE, Day 5 |
| Pilot project/users and support owner | Unknown | Product owner, Day 28 |
| Similarity links: needed, inferred, reviewed, or omitted | Open | Domain owner, Day 14 |
| Whether multiple sources are mandatory in v1 | Assumed one source for schedule only | Sponsor, Day 5 |

## 14. Final recommendation

Approve the 30-day discovery-to-controlled-pilot plan only if the named owners and access to real representative data are available. Do not approve a fixed “fast CPU” promise, production capacity, or a final product stack before benchmark and security gates pass. Keep the model read-only and evidence-bound. Treat authorization, deletion propagation, citation validity, and recovery as first-class product requirements, not post-launch cleanup.

The architecture must retain the diagram's core structure: ticket trees and cross-ticket edges in a graph, embeddings in a vector index, question interpretation, hybrid retrieval and filtering, and answer generation from retrieved evidence. Enterprise readiness comes from proving that each stage is secure, measurable, recoverable, and owned.

## References

- [Neo4j Operations Manual](https://neo4j.com/docs/operations-manual/current/introduction/) — clustering and operations overview.
- [Neo4j online backup](https://neo4j.com/docs/operations-manual/current/backup-restore/online-backup/) — online backup documentation.
- [Qdrant Security and Access Control](https://qdrant.tech/documentation/operations/security/) — self-hosted security configuration.
- [Qdrant Distributed Deployment](https://qdrant.tech/documentation/operations/distributed_deployment/) — distributed deployment concepts.
- [Sentence Transformers usage](https://sbert.net/docs/sentence_transformer/usage/usage.html) — embedding and semantic-search tasks.
- [Ollama nomic-embed-text](https://ollama.com/library/nomic-embed-text) — local embedding model details and embedding-only use.
- [OWASP Top 10 for LLM Applications](https://owasp.org/projects/top-10-for-large-language-model-applications) — LLM application risk guidance.

