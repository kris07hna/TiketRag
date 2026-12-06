"""Tests for GraphWriter, VectorIndexer, and IngestionPipeline (PRD I/G/V)."""

from pathlib import Path

from tiketrag.ingestion.connectors import FixtureConnector
from tiketrag.ingestion.graph_writer import InMemoryGraphStore
from tiketrag.ingestion.outbox import InMemoryOutboxRepository
from tiketrag.ingestion.pipeline import IngestionPipeline, extract_passages
from tiketrag.ingestion.vector_indexer import DeterministicTestEmbedder, InMemoryVectorStore
from tiketrag.schemas import ACLContext, EdgeType

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_extract_passages_produces_stable_section_refs() -> None:
    tickets = FixtureConnector(FIXTURES_DIR / "sample_tickets.json").fetch_tickets()
    passages = extract_passages(tickets[0])
    refs = {p.section_ref for p in passages}
    assert "Description" in refs
    assert "Fields" in refs
    assert "Comment #C-101-1" in refs
    assert "Reproduction Steps" in refs


def test_pipeline_ingests_idempotently_and_handles_tombstone() -> None:
    tickets = FixtureConnector(FIXTURES_DIR / "sample_tickets.json").fetch_tickets()
    outbox = InMemoryOutboxRepository()
    graph = InMemoryGraphStore()
    vector = InMemoryVectorStore()
    embedder = DeterministicTestEmbedder()

    pipeline = IngestionPipeline(
        outbox=outbox,
        graph_store=graph,
        vector_store=vector,
        embedder=embedder,
        index_version="v1",
    )

    first_run = pipeline.ingest_batch(tickets, trace_id="tr-1")
    assert first_run.processed == 3
    assert first_run.skipped == 0

    # Replay same batch -> idempotent skip
    second_run = pipeline.ingest_batch(tickets, trace_id="tr-2")
    assert second_run.processed == 0
    assert second_run.skipped == 3

    # Graph traversal respects ACLs (payments-eng cannot see TKT-SEC-901)
    acl_payments = ACLContext(user_id="u1", tenant_id="acme", groups=["payments-eng"])
    neighbors = graph.get_neighbors("TKT-101", acl=acl_payments, max_depth=2)
    assert any(n.ticket_id == "TKT-088" and n.edge_type == EdgeType.CLONE_FROM for n in neighbors)

    # Vector search respects ACLs
    q_vec = embedder.embed_texts(["3DS timeout"])[0]
    hits = vector.search_passages(q_vec, acl=acl_payments, top_k=5)
    assert all(h.ticket_id != "TKT-SEC-901" for h in hits)

    # Tombstone deletion removes from graph and vector
    deleted_ticket = tickets[0].model_copy(update={"source_version": "v2", "deleted": True})
    del_run = pipeline.ingest_batch([deleted_ticket], trace_id="tr-3")
    assert del_run.deleted == 1
    assert "TKT-101" not in graph.get_indexed_versions()
    hits_after = vector.search_passages(q_vec, acl=acl_payments, top_k=5)
    assert all(h.ticket_id != "TKT-101" for h in hits_after)
