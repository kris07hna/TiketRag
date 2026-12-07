"""FastAPI application exposing ingestion, Q&A, feedback, and operational endpoints."""

import time
import uuid
from dataclasses import asdict
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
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


class DirectChatRequest(BaseModel):
    """Direct chat message forwarded to the local LocalAI model."""

    message: str = Field(min_length=1)
    model: str = "qwen3-4b-uncensored-q4"
    max_tokens: int = 512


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

    @app.post("/chat/direct")
    def direct_chat(req: DirectChatRequest) -> dict[str, Any]:
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=180.0, trust_env=False) as client:
                resp = client.post(
                    f"{cfg.localai_base_url.rstrip('/')}/v1/chat/completions",
                    json={
                        "model": req.model,
                        "messages": [{"role": "user", "content": req.message}],
                        "max_tokens": req.max_tokens,
                        "temperature": 0.7,
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
                content = str(payload["choices"][0]["message"]["content"])
                usage = payload.get("usage") or {}
                prompt_tokens = int(usage.get("prompt_tokens", 0))
                completion_tokens = int(usage.get("completion_tokens", 0))
                total_tokens = int(usage.get("total_tokens", prompt_tokens + completion_tokens))
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                tok_per_sec = (
                    round(completion_tokens / (elapsed_ms / 1000.0), 2)
                    if elapsed_ms > 0 and completion_tokens > 0
                    else 0.0
                )
                return {
                    "model": req.model,
                    "reply": content,
                    "latency_ms": elapsed_ms,
                    "tokens_per_sec": tok_per_sec,
                    "usage": {
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "total_tokens": total_tokens,
                    },
                }
        except httpx.HTTPStatusError as exc:
            detail = f"HTTP {exc.response.status_code} from {exc.request.url}: {exc.response.text}"
            raise HTTPException(status_code=502, detail=detail) from exc
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise HTTPException(status_code=502, detail=f"{type(exc).__name__}: {exc}") from exc

    @app.get("/chat", response_class=HTMLResponse)
    def chat_ui() -> str:
        return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>TiketRag Chat</title>
<style>
body {
  font-family: system-ui, sans-serif; max-width: 860px; margin: 1.5rem auto;
  padding: 0 1rem; background: #0f172a; color: #e2e8f0;
}
.stats {
  display: flex; flex-wrap: wrap; gap: 1rem; background: #1e293b;
  border: 1px solid #334155; border-radius: 8px; padding: .75rem 1rem;
  margin-bottom: .75rem; font-size: .9rem;
}
.stat-val { color: #38bdf8; font-weight: 700; }
#log {
  border: 1px solid #334155; border-radius: 8px; padding: 1rem;
  height: 320px; overflow-y: auto; background: #1e293b;
  margin-bottom: .75rem; white-space: pre-wrap;
}
.meta { color: #94a3b8; font-size: .82rem; }
.row { display: flex; gap: .5rem; margin-bottom: .75rem; }
input, select, button {
  padding: .6rem; border-radius: 6px; border: 1px solid #475569;
  background: #1e293b; color: #f8fafc;
}
input { flex: 1; }
button { background: #2563eb; border: none; cursor: pointer; font-weight: 600; }
.err-panel {
  border: 1px solid #7f1d1d; background: #1f1215; border-radius: 8px;
  padding: .75rem 1rem; font-family: monospace; font-size: .82rem;
  max-height: 160px; overflow-y: auto; color: #fca5a5; white-space: pre-wrap;
}
.err-hdr {
  display: flex; justify-content: space-between; align-items: center; margin-bottom: .4rem;
}
</style></head><body>
<h2>TiketRag — Local Uncensored Qwen3-4B Chat</h2>
<div class="stats">
  <div>Speed: <span id="spd" class="stat-val">-- tok/s</span></div>
  <div>Last Tokens: <span id="tok" class="stat-val">--</span></div>
  <div>Latency: <span id="lat" class="stat-val">-- ms</span></div>
  <div>Session Total: <span id="ses" class="stat-val">0 tokens</span></div>
</div>
<div id="log"></div>
<div class="row">
  <select id="model">
    <option value="qwen3-4b-uncensored-q4">qwen3-4b-uncensored-q4</option>
    <option value="qwen3-0.6b-heretic">qwen3-0.6b-heretic</option>
  </select>
  <input id="msg" placeholder="Type a message..." />
  <button onclick="send()">Send</button>
</div>
<div class="err-hdr">
  <strong>Error &amp; Debug Log</strong>
  <button onclick="document.getElementById('errlog').textContent='No errors.'"
          style="padding:.25rem .6rem;background:#334155">Clear</button>
</div>
<div id="errlog" class="err-panel">No errors.</div>
<script>
const log = document.getElementById('log'), msg = document.getElementById('msg');
const errlog = document.getElementById('errlog');
let sessionTokens = 0;
function appendErr(text) {
  const ts = new Date().toISOString();
  if (errlog.textContent === 'No errors.') errlog.textContent = '';
  errlog.textContent += `[${ts}] ${text}\\n`;
  errlog.scrollTop = errlog.scrollHeight;
}
async function send() {
  const text = msg.value.trim(); if (!text) return; msg.value = '';
  log.textContent += 'You: ' + text + '\\n';
  const model = document.getElementById('model').value;
  try {
    const r = await fetch('/chat/direct', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text, model })
    });
    const d = await r.json();
    if (!r.ok) {
      const msgErr = `HTTP ${r.status}: ${d.detail || JSON.stringify(d)}`;
      appendErr(msgErr);
      log.textContent += 'ERROR: ' + msgErr + '\\n\\n';
    } else {
      const u = d.usage || {};
      sessionTokens += (u.total_tokens || 0);
      document.getElementById('spd').textContent = `${d.tokens_per_sec} tok/s`;
      document.getElementById('tok').textContent =
        `in:${u.prompt_tokens || 0} out:${u.completion_tokens || 0} total:${u.total_tokens || 0}`;
      document.getElementById('lat').textContent = `${d.latency_ms} ms`;
      document.getElementById('ses').textContent = `${sessionTokens} tokens`;
      log.textContent += `AI: ${d.reply}\\n`;
      log.textContent += `[${d.model} | ${d.tokens_per_sec} tok/s | ` +
        `in:${u.prompt_tokens || 0} out:${u.completion_tokens || 0} | ${d.latency_ms} ms]\\n\\n`;
    }
  } catch (e) {
    appendErr(`Network/Fetch error: ${e}`);
    log.textContent += `ERROR: ${e}\\n\\n`;
  }
  log.scrollTop = log.scrollHeight;
}
msg.addEventListener('keydown', e => { if (e.key === 'Enter') send(); });
</script></body></html>"""

    return app


app = create_app()
