"""Tests for LocalAI OpenAI-compatible embedder and answer model clients."""

import json

import httpx

from tiketrag.ingestion.vector_indexer import LocalAIEmbedder
from tiketrag.query.generator import GroundedAnswerGenerator, LocalAIAnswerModel
from tiketrag.schemas import (
    ACLContext,
    EvidenceBundle,
    EvidenceItem,
    QueryIntent,
    QueryPlan,
    SectionType,
)


def test_localai_embedder_parses_openai_embeddings() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/embeddings"
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.2, 0.8]},
                    {"index": 0, "embedding": [0.9, 0.1]},
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://localhost:8080")
    embedder = LocalAIEmbedder(client=client)
    vectors = embedder.embed_texts(["first", "second"])
    assert vectors == [[0.9, 0.1], [0.2, 0.8]]


def test_localai_answer_model_and_citation_validation() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        payload = {
            "answer": "Pool exhaustion caused the timeout [TKT-101 § Description].",
            "citations": [
                {
                    "ticket_id": "TKT-101",
                    "section_ref": "Description",
                    "passage_id": "P-1",
                }
            ],
            "abstained": False,
            "abstention_reason": None,
            "has_conflict": False,
        }
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(payload)}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://localhost:8080")
    model = LocalAIAnswerModel(client=client, model_name="qwen3-4b-uncensored-q4")
    generator = GroundedAnswerGenerator(model=model, index_version="v1")

    plan = QueryPlan(
        query_id="Q-1",
        raw_question="Why did TKT-101 time out?",
        acl_context=ACLContext(user_id="u1", tenant_id="acme", groups=["payments-eng"]),
        ticket_ids=["TKT-101"],
        intent=QueryIntent.ROOT_CAUSE,
    )
    bundle = EvidenceBundle(
        query_id="Q-1",
        items=[
            EvidenceItem(
                passage_id="P-1",
                ticket_id="TKT-101",
                section=SectionType.DESCRIPTION,
                section_ref="Description",
                text="Gateway connection pool exhaustion.",
                source_version="v1",
                score=0.95,
            )
        ],
    )

    answer = generator.answer(plan, bundle)
    assert answer.abstained is False
    assert answer.model_version == "qwen3-4b-uncensored-q4"
    assert answer.citations[0].ticket_id == "TKT-101"
