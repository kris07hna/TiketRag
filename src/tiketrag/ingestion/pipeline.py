"""Idempotent ingestion pipeline coordinating Outbox, GraphStore, and VectorStore."""

import re
import unicodedata
from dataclasses import dataclass

from tiketrag.ingestion.graph_writer import GraphStore
from tiketrag.ingestion.outbox import OutboxRepository
from tiketrag.ingestion.vector_indexer import Embedder, PassageRecord, VectorStore
from tiketrag.schemas import SectionType, TicketTree


@dataclass
class IngestionSummary:
    """Result counts for an ingestion batch."""

    processed: int = 0
    skipped: int = 0
    deleted: int = 0
    failed: int = 0


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_SPACE_RE = re.compile(r"[ \t]+")


def normalize_ticket_text(text: str) -> str:
    """Strip HTML tags, normalize Unicode (NFKC), and collapse extra whitespace."""
    normalized = unicodedata.normalize("NFKC", text)
    no_html = _HTML_TAG_RE.sub(" ", normalized)
    collapsed = _MULTI_SPACE_RE.sub(" ", no_html)
    lines = [line.strip() for line in collapsed.splitlines() if line.strip()]
    return "\n".join(lines)


def chunk_text(text: str, chunk_size: int = 700, overlap: int = 100) -> list[str]:
    """Split long text into overlapping chunks without breaking words."""
    cleaned = normalize_ticket_text(text)
    if len(cleaned) <= chunk_size:
        return [cleaned] if cleaned else []

    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + chunk_size)
        if end < len(cleaned):
            split_at = cleaned.rfind(" ", start, end)
            if split_at > start + chunk_size // 2:
                end = split_at
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(cleaned):
            break
        start = max(end - overlap, start + 1)
    return chunks


def extract_passages(
    ticket: TicketTree,
    embedding_model: str = "nomic-embed-text",
    index_version: str = "v1",
    chunk_size: int = 700,
    overlap: int = 100,
) -> list[PassageRecord]:
    """Decompose a TicketTree into versioned, ACL-scoped searchable passages."""
    base_kwargs = {
        "ticket_id": ticket.ticket_id,
        "tenant_id": ticket.tenant_id,
        "project_id": ticket.project_id,
        "source_version": ticket.source_version,
        "allowed_groups": ticket.acl.allowed_groups,
        "priority": ticket.fields.priority.value if ticket.fields.priority else None,
        "root_cause": ticket.fields.root_cause,
        "impact_area": ticket.fields.impact_area,
        "embedding_model": embedding_model,
        "index_version": index_version,
    }
    passages: list[PassageRecord] = []

    if ticket.description and ticket.description.text.strip():
        full_desc = f"{ticket.title}\n{ticket.description.text}"
        desc_chunks = chunk_text(full_desc, chunk_size=chunk_size, overlap=overlap)
        for idx, chunk in enumerate(desc_chunks):
            ref = (
                "Description"
                if len(desc_chunks) == 1
                else f"Description (part {idx + 1}/{len(desc_chunks)})"
            )
            pid_suffix = "" if len(desc_chunks) == 1 else f"::c{idx}"
            passages.append(
                PassageRecord(
                    passage_id=f"{ticket.ticket_id}::desc::{ticket.source_version}{pid_suffix}",
                    section=SectionType.DESCRIPTION,
                    section_ref=ref,
                    text=chunk,
                    **base_kwargs,  # type: ignore[arg-type]
                )
            )

    fields_summary = (
        f"Title: {ticket.title} | Status: {ticket.fields.status} | "
        f"Priority: {ticket.fields.priority.value if ticket.fields.priority else 'unset'} | "
        f"Root Cause: {ticket.fields.root_cause or 'unknown'} | "
        f"Impact Area: {ticket.fields.impact_area or 'unknown'}"
    )
    passages.append(
        PassageRecord(
            passage_id=f"{ticket.ticket_id}::fields::{ticket.source_version}",
            section=SectionType.FIELDS,
            section_ref="Fields",
            text=fields_summary,
            **base_kwargs,  # type: ignore[arg-type]
        )
    )

    for comment in ticket.comments:
        if comment.body.strip():
            c_chunks = chunk_text(comment.body, chunk_size=chunk_size, overlap=overlap)
            for idx, chunk in enumerate(c_chunks):
                ref = (
                    f"Comment #{comment.comment_id}"
                    if len(c_chunks) == 1
                    else f"Comment #{comment.comment_id} (part {idx + 1}/{len(c_chunks)})"
                )
                pid_suffix = "" if len(c_chunks) == 1 else f"::c{idx}"
                passages.append(
                    PassageRecord(
                        passage_id=(
                            f"{ticket.ticket_id}::comment::{comment.comment_id}"
                            f"::{ticket.source_version}{pid_suffix}"
                        ),
                        section=SectionType.COMMENT,
                        section_ref=ref,
                        text=chunk,
                        **base_kwargs,  # type: ignore[arg-type]
                    )
                )

    if ticket.reproduction_steps:
        steps_text = "\n".join(
            f"Step {s.step_number}: {s.instruction}"
            + (f" (Expected: {s.expected_outcome})" if s.expected_outcome else "")
            for s in ticket.reproduction_steps
        )
        passages.append(
            PassageRecord(
                passage_id=f"{ticket.ticket_id}::repro::{ticket.source_version}",
                section=SectionType.REPRODUCTION_STEPS,
                section_ref="Reproduction Steps",
                text=steps_text,
                **base_kwargs,  # type: ignore[arg-type]
            )
        )

    return passages


class IngestionPipeline:
    """Coordinates idempotent ingestion across Outbox, GraphStore, and VectorStore."""

    def __init__(
        self,
        outbox: OutboxRepository,
        graph_store: GraphStore,
        vector_store: VectorStore,
        embedder: Embedder,
        index_version: str = "v1",
    ) -> None:
        self._outbox = outbox
        self._graph = graph_store
        self._vector = vector_store
        self._embedder = embedder
        self._index_version = index_version

    def ingest_batch(self, tickets: list[TicketTree], trace_id: str) -> IngestionSummary:
        """Ingest a batch of TicketTrees idempotently."""
        summary = IngestionSummary()
        for ticket in tickets:
            enqueued = self._outbox.enqueue(ticket.ticket_id, ticket.source_version, trace_id)
            if not enqueued:
                summary.skipped += 1
                continue

            try:
                if ticket.deleted:
                    self._graph.delete_ticket_tree(ticket.ticket_id)
                    self._vector.delete_ticket_passages(ticket.ticket_id)
                    self._outbox.mark_completed(ticket.ticket_id, ticket.source_version)
                    summary.deleted += 1
                    continue

                self._graph.upsert_ticket_tree(ticket)
                passages = extract_passages(
                    ticket,
                    embedding_model=self._embedder.model_name,
                    index_version=self._index_version,
                )
                self._vector.delete_ticket_passages(ticket.ticket_id)
                if passages:
                    vectors = self._embedder.embed_texts([p.text for p in passages])
                    self._vector.upsert_passages(passages, vectors)
                self._outbox.mark_completed(ticket.ticket_id, ticket.source_version)
                summary.processed += 1
            except Exception as exc:
                self._outbox.mark_failed(ticket.ticket_id, ticket.source_version, str(exc))
                summary.failed += 1
        return summary
