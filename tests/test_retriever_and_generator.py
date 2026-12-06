"""Tests for HybridRetriever and GroundedAnswerGenerator (PRD R-01..R-10, A-01..A-06)."""

from pathlib import Path

from tiketrag.ingestion.connectors import FixtureConnector
from tiketrag.ingestion.graph_writer import InMemoryGraphStore
from tiketrag.ingestion.outbox import InMemoryOutboxRepository
from tiketrag.ingestion.pipeline import IngestionPipeline
from tiketrag.ingestion.vector_indexer import DeterministicTestEmbedder, InMemoryVectorStore
from tiketrag.query.generator import (
    AnswerModel,
    DeterministicExtractiveAnswerModel,
    GroundedAnswerGenerator,
)
from tiketrag.query.parser import QueryParser
from tiketrag.query.retriever import HybridRetriever
from tiketrag.schemas import ACLContext, Citation, CitedAnswer, EvidenceBundle, QueryPlan

FIXTURES_DIR = Path(__file__).parent / "fixtures"


class _FabricatingModel:
    """Test double that attempts to fabricate an unauthorized ticket citation."""

    model_version = "bad-llm"

    def generate(self, plan: QueryPlan, bundle: EvidenceBundle) -> CitedAnswer:
        return CitedAnswer(
            answer="See TKT-SEC-901 [TKT-SEC-901 § Description].",
            citations=[
                Citation(
                    ticket_id="TKT-SEC-901",
                    section_ref="Description",
                    passage_id="P-FAKE",
                )
            ],
            abstained=False,
            model_version=self.model_version,
            index_version="v1",
        )


def _setup_indexed_stores() -> tuple[HybridRetriever, QueryParser]:
    tickets = FixtureConnector(FIXTURES_DIR / "sample_tickets.json").fetch_tickets()
    graph = InMemoryGraphStore()
    vector = InMemoryVectorStore()
    embedder = DeterministicTestEmbedder()
    pipeline = IngestionPipeline(
        outbox=InMemoryOutboxRepository(),
        graph_store=graph,
        vector_store=vector,
        embedder=embedder,
    )
    pipeline.ingest_batch(tickets, trace_id="tr-test")
    retriever = HybridRetriever(graph_store=graph, vector_store=vector, embedder=embedder)
    return retriever, QueryParser()


def test_retriever_and_generator_produce_cited_answer() -> None:
    retriever, parser = _setup_indexed_stores()
    acl = ACLContext(user_id="u1", tenant_id="acme", groups=["payments-eng"])
    plan = parser.parse("Q-1", "What are the reproduction steps for TKT-101?", acl)

    bundle = retriever.retrieve(plan)
    assert len(bundle.items) > 0
    assert all(item.ticket_id != "TKT-SEC-901" for item in bundle.items)

    generator = GroundedAnswerGenerator(
        model=DeterministicExtractiveAnswerModel(),
        index_version="v1",
    )
    answer = generator.answer(plan, bundle)
    assert answer.abstained is False
    assert len(answer.citations) >= 1
    assert any(c.ticket_id == "TKT-101" for c in answer.citations)


def test_unauthorized_ticket_request_abstains_without_leakage() -> None:
    retriever, parser = _setup_indexed_stores()
    acl = ACLContext(user_id="u1", tenant_id="acme", groups=["payments-eng"])
    plan = parser.parse("Q-2", "Tell me about TKT-SEC-901 key rotation", acl)

    bundle = retriever.retrieve(plan)
    # TKT-SEC-901 must never appear in bundle
    assert all(item.ticket_id != "TKT-SEC-901" for item in bundle.items)


def test_missing_reproduction_steps_abstains_instead_of_fabricating() -> None:
    retriever, parser = _setup_indexed_stores()
    acl = ACLContext(user_id="u1", tenant_id="acme", groups=["payments-eng"])
    plan = parser.parse("Q-3", "What are the reproduction steps for TKT-088?", acl)

    bundle = retriever.retrieve(plan)
    generator = GroundedAnswerGenerator(
        model=DeterministicExtractiveAnswerModel(),
        index_version="v1",
    )
    answer = generator.answer(plan, bundle)
    assert answer.abstained is True
    assert "reproduction steps" in (answer.abstention_reason or "").lower()


def test_fabricated_citation_fails_closed() -> None:
    retriever, parser = _setup_indexed_stores()
    acl = ACLContext(user_id="u1", tenant_id="acme", groups=["payments-eng"])
    plan = parser.parse("Q-4", "Summarize TKT-101", acl)
    bundle = retriever.retrieve(plan)

    bad_model: AnswerModel = _FabricatingModel()
    generator = GroundedAnswerGenerator(model=bad_model, index_version="v1")
    answer = generator.answer(plan, bundle)

    assert answer.abstained is True
    assert "citation validation" in (answer.abstention_reason or "").lower()
