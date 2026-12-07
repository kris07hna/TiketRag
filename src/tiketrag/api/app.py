"""FastAPI application exposing ingestion, Q&A, feedback, and operational endpoints."""

import time
import uuid
from dataclasses import asdict
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from tiketrag import __version__
from tiketrag.audit import AuditRecord, AuditStore, FeedbackRecord
from tiketrag.config import Settings
from tiketrag.ingestion.connectors import PlaneConnector
from tiketrag.ingestion.graph_writer import GraphStore, InMemoryGraphStore
from tiketrag.ingestion.outbox import InMemoryOutboxRepository, OutboxRepository
from tiketrag.ingestion.pipeline import IngestionPipeline
from tiketrag.ingestion.vector_indexer import (
    DeterministicTestEmbedder,
    Embedder,
    InMemoryVectorStore,
    VectorStore,
)
from tiketrag.query.acl import AuthorizationError
from tiketrag.query.cache import ACLScopedQueryCache
from tiketrag.query.generator import (
    AnswerModel,
    DeterministicExtractiveAnswerModel,
    GroundedAnswerGenerator,
    LocalAIAnswerModel,
    OllamaAnswerModel,
)
from tiketrag.query.parser import QueryParser
from tiketrag.query.retriever import HybridRetriever
from tiketrag.schemas import ACLContext, CitedAnswer, TicketTree


class IngestTicketsRequest(BaseModel):
    """Payload for direct TicketTree batch ingestion."""

    tickets: list[TicketTree]
    trace_id: str = Field(default_factory=lambda: str(uuid.uuid4()))


class PlaneIngestRequest(BaseModel):
    """Payload to trigger ingestion from a Plane (open-source Jira-like) project."""

    base_url: str
    api_key: str
    workspace_slug: str
    project_id: str
    project_key: str = "TKT"
    allowed_groups: list[str] = Field(default_factory=lambda: ["default"])


class QueryRequest(BaseModel):
    """Authenticated natural-language Q&A request."""

    question: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    groups: list[str] = Field(default_factory=list)


class FeedbackRequest(BaseModel):
    """User feedback payload."""

    query_id: str = Field(min_length=1)
    helpful: bool
    reason: str | None = None


def create_app(
    settings: Settings | None = None,
    outbox: OutboxRepository | None = None,
    graph_store: GraphStore | None = None,
    vector_store: VectorStore | None = None,
    embedder: Embedder | None = None,
    answer_model: AnswerModel | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or Settings()
    outbox_repo = outbox or InMemoryOutboxRepository()
    graph = graph_store or InMemoryGraphStore()
    vector = vector_store or InMemoryVectorStore()
    emb = embedder or DeterministicTestEmbedder()
    if answer_model is not None:
        model: AnswerModel = answer_model
    elif cfg.llm_provider == "localai":
        model = LocalAIAnswerModel(
            base_url=cfg.localai_base_url,
            model_name=cfg.llm_model,
            index_version=cfg.index_version,
        )
    elif cfg.llm_provider == "ollama":
        model = OllamaAnswerModel(
            base_url=cfg.ollama_base_url,
            model_name=cfg.llm_model,
            index_version=cfg.index_version,
        )
    else:
        model = DeterministicExtractiveAnswerModel()

    pipeline = IngestionPipeline(
        outbox=outbox_repo,
        graph_store=graph,
        vector_store=vector,
        embedder=emb,
        index_version=cfg.index_version,
    )
    parser = QueryParser()
    retriever = HybridRetriever(graph_store=graph, vector_store=vector, embedder=emb)
    generator = GroundedAnswerGenerator(
        model=model, index_version=cfg.index_version, fast_path=True
    )
    query_cache = ACLScopedQueryCache()
    audit_store = AuditStore()

    app = FastAPI(
        title="TiketRag API",
        version=__version__,
        description="Permission-aware Enterprise Ticket Knowledge Graph & Grounded Q&A",
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.post("/ingest/tickets")
    def ingest_tickets(req: IngestTicketsRequest) -> dict[str, int]:
        summary = pipeline.ingest_batch(req.tickets, trace_id=req.trace_id)
        query_cache.invalidate_all()
        return asdict(summary)

    @app.post("/ingest/plane")
    def ingest_plane(req: PlaneIngestRequest) -> dict[str, int]:
        connector = PlaneConnector(
            base_url=req.base_url,
            api_key=req.api_key,
            workspace_slug=req.workspace_slug,
            project_id=req.project_id,
            project_key=req.project_key,
            allowed_groups=req.allowed_groups,
        )
        tickets = connector.fetch_tickets()
        summary = pipeline.ingest_batch(tickets, trace_id=str(uuid.uuid4()))
        query_cache.invalidate_all()
        return asdict(summary)

    @app.post("/query", response_model=CitedAnswer)
    def query(req: QueryRequest) -> CitedAnswer:
        t0 = time.perf_counter()
        query_id = str(uuid.uuid4())
        acl = ACLContext(user_id=req.user_id, tenant_id=req.tenant_id, groups=req.groups)
        try:
            plan = parser.parse(query_id=query_id, question=req.question, acl=acl)
            cached = query_cache.get(acl, req.question)
            if cached is not None:
                return cached
            bundle = retriever.retrieve(plan)
            answer = generator.answer(plan, bundle)
            query_cache.put(acl, req.question, answer)
        except AuthorizationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        audit_store.record_query(
            AuditRecord(
                query_id=query_id,
                user_id=req.user_id,
                tenant_id=req.tenant_id,
                evidence_ids=[item.passage_id for item in bundle.items],
                abstained=answer.abstained,
                has_conflict=answer.has_conflict,
                model_version=answer.model_version,
                index_version=answer.index_version,
                latency_ms=latency_ms,
            )
        )
        return answer

    @app.post("/feedback")
    def submit_feedback(req: FeedbackRequest) -> dict[str, bool]:
        audit_store.record_feedback(
            FeedbackRecord(query_id=req.query_id, helpful=req.helpful, reason=req.reason)
        )
        return {"recorded": True}

    @app.get("/audit")
    def list_audit() -> list[dict[str, Any]]:
        return [asdict(ev) for ev in audit_store.events]

    @app.get("/status")
    def operator_status() -> dict[str, Any]:
        return {
            "indexed_tickets": len(graph.get_indexed_versions()),
            "pending_jobs": len(outbox_repo.pending_jobs()),
            "dlq_items": len(outbox_repo.dlq_items()),
        }

    return app


app = create_app()
