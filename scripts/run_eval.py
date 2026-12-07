"""Evaluation benchmark runner for TiketRag against live LocalAI or deterministic model."""

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

from tiketrag.config import Settings
from tiketrag.ingestion.connectors import FixtureConnector
from tiketrag.ingestion.graph_writer import InMemoryGraphStore
from tiketrag.ingestion.outbox import InMemoryOutboxRepository
from tiketrag.ingestion.pipeline import IngestionPipeline
from tiketrag.ingestion.vector_indexer import DeterministicTestEmbedder, InMemoryVectorStore
from tiketrag.query.generator import (
    AnswerModel,
    DeterministicExtractiveAnswerModel,
    GroundedAnswerGenerator,
    LocalAIAnswerModel,
)
from tiketrag.query.parser import QueryParser
from tiketrag.query.retriever import HybridRetriever
from tiketrag.schemas import ACLContext, validate_citations_against_bundle


def run_evaluation(
    tickets_path: Path,
    eval_path: Path,
    provider: str = "localai",
    eval_limit: int = 10,
    out_path: Path = Path("eval_outputs/eval_report.json"),
) -> dict[str, Any]:
    """Ingest industry tickets, run eval questions, and compute quality/latency metrics."""
    cfg = Settings()
    tickets = FixtureConnector(tickets_path).fetch_tickets()
    raw_eval: list[dict[str, Any]] = json.loads(eval_path.read_text(encoding="utf-8"))
    eval_items = raw_eval[:eval_limit]

    graph = InMemoryGraphStore()
    vector = InMemoryVectorStore()
    embedder = DeterministicTestEmbedder()
    pipeline = IngestionPipeline(
        outbox=InMemoryOutboxRepository(),
        graph_store=graph,
        vector_store=vector,
        embedder=embedder,
        index_version=cfg.index_version,
    )
    ingest_t0 = time.perf_counter()
    ingest_summary = pipeline.ingest_batch(tickets, trace_id="eval-ingest")
    ingest_ms = round((time.perf_counter() - ingest_t0) * 1000.0, 2)

    model: AnswerModel
    if provider == "localai":
        model = LocalAIAnswerModel(
            base_url=cfg.localai_base_url,
            model_name=cfg.llm_model,
            index_version=cfg.index_version,
        )
    else:
        model = DeterministicExtractiveAnswerModel()

    parser = QueryParser()
    retriever = HybridRetriever(graph_store=graph, vector_store=vector, embedder=embedder)
    generator = GroundedAnswerGenerator(model=model, index_version=cfg.index_version)

    latencies: list[float] = []
    valid_citations = 0
    abstained = 0
    unauthorized_leaks = 0
    recall_hits = 0
    reciprocal_ranks: list[float] = []
    results: list[dict[str, Any]] = []

    for idx, item in enumerate(eval_items, start=1):
        question = str(item["question"])
        expected_tid = str(item["expected_ticket_id"])
        groups = list(item["allowed_groups"])
        acl = ACLContext(user_id=f"eval-user-{idx}", tenant_id="acme", groups=groups)

        t0 = time.perf_counter()
        plan = parser.parse(query_id=f"EVAL-{idx}", question=question, acl=acl)
        bundle = retriever.retrieve(plan)
        answer = generator.answer(plan, bundle)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        latencies.append(elapsed_ms)

        cit_ok = validate_citations_against_bundle(answer, bundle)
        if cit_ok:
            valid_citations += 1
        if answer.abstained:
            abstained += 1

        retrieved_tids = [ev.ticket_id for ev in bundle.items]
        if expected_tid in retrieved_tids:
            recall_hits += 1
            first_rank = retrieved_tids.index(expected_tid) + 1
            reciprocal_ranks.append(1.0 / first_rank)
        else:
            reciprocal_ranks.append(0.0)

        # Cross-user ACL isolation check on restricted SECURITY tickets
        if item.get("expect_abstain_for_unauthorized"):
            unauth_acl = ACLContext(
                user_id="unauth-user", tenant_id="acme", groups=["payments-eng"]
            )
            u_plan = parser.parse(query_id=f"EVAL-UNAUTH-{idx}", question=question, acl=unauth_acl)
            u_bundle = retriever.retrieve(u_plan)
            if any(ev.ticket_id == expected_tid for ev in u_bundle.items):
                unauthorized_leaks += 1

        results.append(
            {
                "query_id": plan.query_id,
                "expected_ticket_id": expected_tid,
                "abstained": answer.abstained,
                "citation_valid": cit_ok,
                "citations_count": len(answer.citations),
                "latency_ms": elapsed_ms,
                "answer_preview": answer.answer[:160],
            }
        )

    sorted_lat = sorted(latencies)
    p50 = statistics.median(sorted_lat) if sorted_lat else 0.0
    p95_idx = min(len(sorted_lat) - 1, int(0.95 * len(sorted_lat))) if sorted_lat else 0
    p95 = sorted_lat[p95_idx] if sorted_lat else 0.0

    n_eval = max(1, len(eval_items))
    report: dict[str, Any] = {
        "provider": provider,
        "model": model.model_version,
        "tickets_ingested": ingest_summary.processed,
        "ingest_ms": ingest_ms,
        "eval_questions": len(eval_items),
        "recall_at_k": round(recall_hits / n_eval, 3),
        "mrr": round(sum(reciprocal_ranks) / n_eval, 3),
        "citation_valid_rate": round(valid_citations / n_eval, 3),
        "abstained_count": abstained,
        "unauthorized_leaks": unauthorized_leaks,
        "latency_p50_ms": round(p50, 2),
        "latency_p95_ms": round(p95, 2),
        "results": results,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    argp = argparse.ArgumentParser(description="Run TiketRag evaluation benchmark.")
    argp.add_argument("--tickets", type=Path, default=Path("data/industry_tickets_2500.json"))
    argp.add_argument("--eval", type=Path, default=Path("data/industry_eval_questions.json"))
    argp.add_argument("--provider", choices=["localai", "deterministic"], default="localai")
    argp.add_argument("--limit", type=int, default=10)
    argp.add_argument("--out", type=Path, default=Path("eval_outputs/eval_report.json"))
    args = argp.parse_args()

    report = run_evaluation(
        tickets_path=args.tickets,
        eval_path=args.eval,
        provider=args.provider,
        eval_limit=args.limit,
        out_path=args.out,
    )
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2))


if __name__ == "__main__":
    main()
