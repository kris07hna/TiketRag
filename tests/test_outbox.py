"""Tests for Outbox idempotency, retries, DLQ, and reconciliation (PRD I-03, I-07, I-08, I-09)."""

from tiketrag.ingestion.outbox import (
    InMemoryOutboxRepository,
    JobStatus,
    reconcile_source_vs_indexed,
)


def test_outbox_idempotent_enqueue_prevents_duplicate_processing() -> None:
    repo = InMemoryOutboxRepository(max_attempts=2)
    first = repo.enqueue(ticket_id="TKT-101", source_version="v1", trace_id="tr-1")
    second = repo.enqueue(ticket_id="TKT-101", source_version="v1", trace_id="tr-2")

    assert first is True
    assert second is False
    assert len(repo.pending_jobs()) == 1

    # Newer version is enqueued
    third = repo.enqueue(ticket_id="TKT-101", source_version="v2", trace_id="tr-3")
    assert third is True
    assert len(repo.pending_jobs()) == 2


def test_outbox_retries_and_routes_poison_record_to_dlq() -> None:
    repo = InMemoryOutboxRepository(max_attempts=2)
    repo.enqueue(ticket_id="TKT-999", source_version="v1", trace_id="tr-9")

    repo.mark_failed("TKT-999", "v1", "transient timeout")
    assert len(repo.pending_jobs()) == 1
    assert len(repo.dlq_items()) == 0

    repo.mark_failed("TKT-999", "v1", "permanent schema failure")
    assert len(repo.pending_jobs()) == 0
    dlq = repo.dlq_items()
    assert len(dlq) == 1
    assert dlq[0].ticket_id == "TKT-999"
    assert dlq[0].attempts == 2

    # Operator replay moves it back to pending
    replayed = repo.replay_dlq_item("TKT-999", "v1")
    assert replayed is True
    assert len(repo.dlq_items()) == 0
    assert len(repo.pending_jobs()) == 1
    assert repo.pending_jobs()[0].status == JobStatus.PENDING


def test_reconcile_source_vs_indexed_reports_missing_and_stale() -> None:
    source = {"TKT-1": "v2", "TKT-2": "v1", "TKT-3": "v1"}
    indexed = {"TKT-1": "v1", "TKT-2": "v1", "TKT-OLD": "v1"}

    report = reconcile_source_vs_indexed(source, indexed)
    assert report.missing_or_stale == ["TKT-1", "TKT-3"]
    assert report.orphaned_indexed == ["TKT-OLD"]
