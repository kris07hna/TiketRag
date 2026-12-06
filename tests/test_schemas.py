"""Schema contract tests for TiketRag (Phase 1 TDD)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from tiketrag.schemas import (
    ACLContext,
    ACLScope,
    Citation,
    CitedAnswer,
    EdgeType,
    EvidenceBundle,
    EvidenceItem,
    Priority,
    QueryIntent,
    QueryPlan,
    ReproductionStep,
    SectionType,
    TicketComment,
    TicketDescription,
    TicketEdge,
    TicketFields,
    TicketTree,
    validate_citations_against_bundle,
)


def test_ticket_tree_validates_complete_structure() -> None:
    ticket = TicketTree(
        ticket_id="TKT-101",
        tenant_id="acme",
        project_id="PAYMENTS",
        source_version="v1",
        title="Checkout timeout on 3DS redirect",
        description=TicketDescription(
            node_id="TKT-101#desc",
            text="Users experience a 30s timeout during 3DS challenge.",
        ),
        fields=TicketFields(
            priority=Priority.HIGH,
            status="Open",
            root_cause="Gateway connection pool exhaustion",
            impact_area="Checkout",
        ),
        comments=[
            TicketComment(
                comment_id="C-1",
                author_id="eng-alice",
                created_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
                body="Reproduced on staging with 50 concurrent users.",
            )
        ],
        reproduction_steps=[
            ReproductionStep(
                step_number=1,
                instruction="Initiate card payment with 3DS enabled.",
                expected_outcome="Redirect completes within 2s.",
            )
        ],
        edges=[
            TicketEdge(
                edge_type=EdgeType.CLONE_FROM,
                target_ticket_id="TKT-088",
                inferred=False,
            )
        ],
        acl=ACLScope(
            tenant_id="acme",
            project_id="PAYMENTS",
            allowed_groups=["payments-eng", "support-l2"],
        ),
    )

    assert ticket.ticket_id == "TKT-101"
    assert ticket.fields.priority == Priority.HIGH
    assert ticket.edges[0].inferred is False
    assert ticket.deleted is False


def test_inferred_edge_requires_confidence_score() -> None:
    with pytest.raises(ValidationError):
        TicketEdge(
            edge_type=EdgeType.SIMILAR_TO,
            target_ticket_id="TKT-102",
            inferred=True,
            confidence=None,
        )


def test_query_plan_rejects_empty_question() -> None:
    with pytest.raises(ValidationError):
        QueryPlan(
            query_id="Q-1",
            raw_question="   ",
            acl_context=ACLContext(
                user_id="user-1",
                tenant_id="acme",
                groups=["support-l2"],
            ),
            intent=QueryIntent.SUMMARY,
        )


def test_citation_validation_rejects_fabricated_reference() -> None:
    bundle = EvidenceBundle(
        query_id="Q-1",
        items=[
            EvidenceItem(
                passage_id="P-1",
                ticket_id="TKT-101",
                section=SectionType.DESCRIPTION,
                section_ref="Description",
                text="Gateway pool exhausted at 50 concurrent users.",
                source_version="v1",
                score=0.92,
            )
        ],
    )

    valid_answer = CitedAnswer(
        answer="The timeout is caused by gateway pool exhaustion [TKT-101 § Description].",
        citations=[
            Citation(
                ticket_id="TKT-101",
                section_ref="Description",
                passage_id="P-1",
            )
        ],
        abstained=False,
        model_version="qwen2.5:3b",
        index_version="v1",
    )
    assert validate_citations_against_bundle(valid_answer, bundle) is True

    fabricated_answer = CitedAnswer(
        answer="Fixed in TKT-999 [TKT-999 § Comment #1].",
        citations=[
            Citation(
                ticket_id="TKT-999",
                section_ref="Comment #1",
                passage_id="P-999",
            )
        ],
        abstained=False,
        model_version="qwen2.5:3b",
        index_version="v1",
    )
    assert validate_citations_against_bundle(fabricated_answer, bundle) is False


def test_sample_json_fixtures_validate_as_ticket_trees() -> None:
    fixture_path = Path(__file__).parent / "fixtures" / "sample_tickets.json"
    raw_items = json.loads(fixture_path.read_text(encoding="utf-8"))
    trees = [TicketTree.model_validate(item) for item in raw_items]

    assert len(trees) == 3
    assert {t.ticket_id for t in trees} == {"TKT-101", "TKT-088", "TKT-SEC-901"}
    assert trees[2].acl.allowed_groups == ["security-ops"]
