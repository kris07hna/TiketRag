"""Tests for HTML/Unicode preprocessing, BM25+RRF reranking, and MLOps eval metrics."""

from pathlib import Path

from scripts.run_eval import run_evaluation

from tiketrag.ingestion.pipeline import normalize_ticket_text
from tiketrag.ingestion.vector_indexer import VectorHit
from tiketrag.query.reranker import bm25_rrf_rerank
from tiketrag.schemas import QueryIntent, SectionType


def test_normalize_ticket_text_strips_html_and_normalizes_unicode() -> None:
    raw = "<div>  HTTP\u00a0504   timeout  </div>\n\n\n<p>Check <b>pool</b>.</p>"
    cleaned = normalize_ticket_text(raw)
    assert "<" not in cleaned
    assert cleaned == "HTTP 504 timeout\nCheck pool ."


def test_bm25_rrf_rerank_promotes_exact_lexical_match() -> None:
    hits = [
        VectorHit(
            passage_id="P-1",
            ticket_id="TKT-1",
            section=SectionType.DESCRIPTION,
            section_ref="Description",
            text="General latency issue in checkout service.",
            source_version="v1",
            score=0.90,
        ),
        VectorHit(
            passage_id="P-2",
            ticket_id="TKT-2",
            section=SectionType.DESCRIPTION,
            section_ref="Description",
            text="Worker pod OOMKilled during nightly backfill due to cache leak.",
            source_version="v1",
            score=0.82,
        ),
    ]
    ranked = bm25_rrf_rerank(
        query="Why was the pod OOMKilled during backfill?",
        hits=hits,
        intent=QueryIntent.ROOT_CAUSE,
        max_items=2,
    )
    assert ranked[0].ticket_id == "TKT-2"


def test_mlops_eval_computes_recall_mrr_and_zero_leaks(tmp_path: Path) -> None:
    tickets_path = Path("data/industry_tickets_2500.json")
    eval_path = Path("data/industry_eval_questions.json")
    if not tickets_path.exists() or not eval_path.exists():
        return

    out_report = tmp_path / "report.json"
    report = run_evaluation(
        tickets_path=tickets_path,
        eval_path=eval_path,
        provider="deterministic",
        eval_limit=25,
        out_path=out_report,
    )
    assert report["tickets_ingested"] == 2500
    assert report["recall_at_k"] == 1.0
    assert report["mrr"] >= 0.75
    assert report["citation_valid_rate"] == 1.0
    assert report["unauthorized_leaks"] == 0
