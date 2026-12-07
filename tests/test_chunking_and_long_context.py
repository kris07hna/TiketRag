"""Tests for overlapping passage chunking on long ticket descriptions and comments."""

from datetime import UTC, datetime

from tiketrag.ingestion.pipeline import chunk_text, extract_passages
from tiketrag.schemas import (
    ACLScope,
    TicketComment,
    TicketDescription,
    TicketFields,
    TicketTree,
)


def test_chunk_text_splits_long_text_with_overlap() -> None:
    long_text = " ".join(f"word{i}" for i in range(250))
    chunks = chunk_text(long_text, chunk_size=300, overlap=50)
    assert len(chunks) > 2
    assert all(len(c) <= 300 for c in chunks)


def test_extract_passages_chunks_long_description_and_comment() -> None:
    long_desc = " ".join(["timeout"] * 220)
    long_comment = " ".join(["stacktrace"] * 220)
    ticket = TicketTree(
        ticket_id="TKT-LONG-1",
        tenant_id="acme",
        project_id="INFRA",
        source_version="v1",
        title="Long incident",
        description=TicketDescription(node_id="TKT-LONG-1#desc", text=long_desc),
        fields=TicketFields(status="Open"),
        comments=[
            TicketComment(
                comment_id="C1",
                author_id="sre-1",
                created_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
                body=long_comment,
            )
        ],
        acl=ACLScope(tenant_id="acme", project_id="INFRA", allowed_groups=["sre-oncall"]),
    )

    passages = extract_passages(ticket, chunk_size=500, overlap=80)
    desc_passages = [p for p in passages if p.section_ref.startswith("Description")]
    comment_passages = [p for p in passages if p.section_ref.startswith("Comment #C1")]

    assert len(desc_passages) >= 3
    assert len(comment_passages) >= 3
    assert "(part 1/" in desc_passages[0].section_ref
