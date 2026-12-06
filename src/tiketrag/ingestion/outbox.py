"""Transactional outbox, idempotency tracking, dead-letter queue, and reconciliation."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol

import psycopg


class JobStatus(StrEnum):
    """Lifecycle states for an ingestion outbox job."""

    PENDING = "pending"
    COMPLETED = "completed"
    DEAD_LETTER = "dead_letter"


@dataclass
class OutboxJob:
    """Single idempotent ingestion job keyed by (ticket_id, source_version)."""

    ticket_id: str
    source_version: str
    trace_id: str
    status: JobStatus = JobStatus.PENDING
    attempts: int = 0
    last_error: str | None = None
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class ReconciliationReport:
    """Comparison between source ticket versions and indexed versions."""

    missing_or_stale: list[str]
    orphaned_indexed: list[str]


class OutboxRepository(Protocol):
    """Protocol for outbox & DLQ persistence."""

    def enqueue(self, ticket_id: str, source_version: str, trace_id: str) -> bool: ...
    def pending_jobs(self) -> list[OutboxJob]: ...
    def mark_completed(self, ticket_id: str, source_version: str) -> None: ...
    def mark_failed(self, ticket_id: str, source_version: str, error: str) -> None: ...
    def dlq_items(self) -> list[OutboxJob]: ...
    def replay_dlq_item(self, ticket_id: str, source_version: str) -> bool: ...


class InMemoryOutboxRepository:
    """In-memory outbox implementation for fast unit tests and offline mode."""

    def __init__(self, max_attempts: int = 3) -> None:
        self._max_attempts = max_attempts
        self._jobs: dict[tuple[str, str], OutboxJob] = {}

    def enqueue(self, ticket_id: str, source_version: str, trace_id: str) -> bool:
        key = (ticket_id, source_version)
        if key in self._jobs:
            return False
        self._jobs[key] = OutboxJob(
            ticket_id=ticket_id,
            source_version=source_version,
            trace_id=trace_id,
        )
        return True

    def pending_jobs(self) -> list[OutboxJob]:
        return [j for j in self._jobs.values() if j.status == JobStatus.PENDING]

    def mark_completed(self, ticket_id: str, source_version: str) -> None:
        job = self._jobs.get((ticket_id, source_version))
        if job is not None:
            job.status = JobStatus.COMPLETED
            job.updated_at = datetime.now(UTC)

    def mark_failed(self, ticket_id: str, source_version: str, error: str) -> None:
        job = self._jobs.get((ticket_id, source_version))
        if job is None:
            return
        job.attempts += 1
        job.last_error = error[:500]
        job.updated_at = datetime.now(UTC)
        if job.attempts >= self._max_attempts:
            job.status = JobStatus.DEAD_LETTER

    def dlq_items(self) -> list[OutboxJob]:
        return [j for j in self._jobs.values() if j.status == JobStatus.DEAD_LETTER]

    def replay_dlq_item(self, ticket_id: str, source_version: str) -> bool:
        job = self._jobs.get((ticket_id, source_version))
        if job is None or job.status != JobStatus.DEAD_LETTER:
            return False
        job.status = JobStatus.PENDING
        job.attempts = 0
        job.last_error = None
        job.updated_at = datetime.now(UTC)
        return True


class PostgresOutboxRepository:
    """PostgreSQL-backed outbox & DLQ using parameterized SQL."""

    def __init__(self, database_url: str, max_attempts: int = 3) -> None:
        self._database_url = database_url
        self._max_attempts = max_attempts

    def ensure_schema(self) -> None:
        """Create the outbox table if it does not exist."""
        sql = """
        CREATE TABLE IF NOT EXISTS ingestion_outbox (
            ticket_id TEXT NOT NULL,
            source_version TEXT NOT NULL,
            trace_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            last_error TEXT,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (ticket_id, source_version)
        );
        """
        with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
            cur.execute(sql)
            conn.commit()

    def enqueue(self, ticket_id: str, source_version: str, trace_id: str) -> bool:
        sql = """
        INSERT INTO ingestion_outbox (ticket_id, source_version, trace_id, status)
        VALUES (%s, %s, %s, 'pending')
        ON CONFLICT (ticket_id, source_version) DO NOTHING
        RETURNING ticket_id;
        """
        with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
            cur.execute(sql, (ticket_id, source_version, trace_id))
            inserted = cur.fetchone() is not None
            conn.commit()
            return inserted

    def pending_jobs(self) -> list[OutboxJob]:
        return self._fetch_by_status(JobStatus.PENDING)

    def dlq_items(self) -> list[OutboxJob]:
        return self._fetch_by_status(JobStatus.DEAD_LETTER)

    def _fetch_by_status(self, status: JobStatus) -> list[OutboxJob]:
        sql = """
        SELECT ticket_id, source_version, trace_id, status, attempts, last_error, updated_at
        FROM ingestion_outbox
        WHERE status = %s
        ORDER BY updated_at ASC;
        """
        with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
            cur.execute(sql, (status.value,))
            rows = cur.fetchall()
        return [
            OutboxJob(
                ticket_id=r[0],
                source_version=r[1],
                trace_id=r[2],
                status=JobStatus(r[3]),
                attempts=r[4],
                last_error=r[5],
                updated_at=r[6],
            )
            for r in rows
        ]

    def mark_completed(self, ticket_id: str, source_version: str) -> None:
        sql = """
        UPDATE ingestion_outbox
        SET status = 'completed', updated_at = NOW()
        WHERE ticket_id = %s AND source_version = %s;
        """
        with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
            cur.execute(sql, (ticket_id, source_version))
            conn.commit()

    def mark_failed(self, ticket_id: str, source_version: str, error: str) -> None:
        sql = """
        UPDATE ingestion_outbox
        SET attempts = attempts + 1,
            last_error = %s,
            status = CASE WHEN attempts + 1 >= %s THEN 'dead_letter' ELSE status END,
            updated_at = NOW()
        WHERE ticket_id = %s AND source_version = %s;
        """
        with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
            cur.execute(sql, (error[:500], self._max_attempts, ticket_id, source_version))
            conn.commit()

    def replay_dlq_item(self, ticket_id: str, source_version: str) -> bool:
        sql = """
        UPDATE ingestion_outbox
        SET status = 'pending', attempts = 0, last_error = NULL, updated_at = NOW()
        WHERE ticket_id = %s AND source_version = %s AND status = 'dead_letter'
        RETURNING ticket_id;
        """
        with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
            cur.execute(sql, (ticket_id, source_version))
            updated = cur.fetchone() is not None
            conn.commit()
            return updated


def reconcile_source_vs_indexed(
    source_versions: dict[str, str],
    indexed_versions: dict[str, str],
) -> ReconciliationReport:
    """Compare source ticket versions with indexed versions to surface drift."""
    missing_or_stale = sorted(
        tid for tid, ver in source_versions.items() if indexed_versions.get(tid) != ver
    )
    orphaned = sorted(tid for tid in indexed_versions if tid not in source_versions)
    return ReconciliationReport(missing_or_stale=missing_or_stale, orphaned_indexed=orphaned)
