"""Validation and scale tests for the generated enterprise industry dataset."""

from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.generate_industry_dataset import build_eval_questions, generate_dataset

from tiketrag.ingestion.connectors import FixtureConnector
from tiketrag.ingestion.graph_writer import InMemoryGraphStore
from tiketrag.ingestion.outbox import InMemoryOutboxRepository
from tiketrag.ingestion.pipeline import IngestionPipeline
from tiketrag.ingestion.vector_indexer import DeterministicTestEmbedder, InMemoryVectorStore
from tiketrag.query.generator import DeterministicExtractiveAnswerModel, GroundedAnswerGenerator
from tiketrag.query.parser import QueryParser
from tiketrag.query.retriever import HybridRetriever
from tiketrag.schemas import ACLContext


def test_industry_dataset_generation_and_end_to_end_pipeline() -> None:
    tickets = generate_dataset(count=250, seed=42)
    assert len(tickets) == 250

    projects = {t.project_id for t in tickets}
    assert projects == {"PAYMENTS", "AUTH", "BILLING", "INFRA", "SECURITY"}

    eval_set = build_eval_questions(tickets, sample_size=20)
    assert len(eval_set) == 20

    # Round-trip through JSON & FixtureConnector
    with TemporaryDirectory() as tmpdir:
        out_file = Path(tmpdir) / "industry.json"
        import json

        out_file.write_text(
            json.dumps([t.model_dump(mode="json") for t in tickets]),
            encoding="utf-8",
        )
        loaded = FixtureConnector(out_file).fetch_tickets()
        assert len(loaded) == 250

    graph = InMemoryGraphStore()
    vector = InMemoryVectorStore()
    embedder = DeterministicTestEmbedder()
    pipeline = IngestionPipeline(
        outbox=InMemoryOutboxRepository(),
        graph_store=graph,
        vector_store=vector,
        embedder=embedder,
    )
    summary = pipeline.ingest_batch(tickets, trace_id="industry-test")
    assert summary.processed == 250
    assert summary.failed == 0

    # Verify ACL isolation: payments-eng cannot retrieve SECURITY tickets
    retriever = HybridRetriever(graph_store=graph, vector_store=vector, embedder=embedder)
    parser = QueryParser()
    generator = GroundedAnswerGenerator(model=DeterministicExtractiveAnswerModel())

    sec_ticket = next(t for t in tickets if t.project_id == "SECURITY")
    acl_payments = ACLContext(user_id="u1", tenant_id="acme", groups=["payments-eng"])
    plan = parser.parse("Q-SEC", f"What happened in {sec_ticket.ticket_id}?", acl_payments)
    bundle = retriever.retrieve(plan)
    assert all(item.ticket_id != sec_ticket.ticket_id for item in bundle.items)
    ans = generator.answer(plan, bundle)
    assert ans.abstained is True
