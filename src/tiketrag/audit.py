"""Privacy-conscious audit logging (no raw prompts or ticket bodies by default)."""

from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass
class AuditRecord:
    """Metadata-only audit record for a Q&A request."""

    query_id: str
    user_id: str
    tenant_id: str
    evidence_ids: list[str]
    abstained: bool
    has_conflict: bool
    model_version: str
    index_version: str
    latency_ms: float
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class FeedbackRecord:
    """User feedback on an answer (never mutates source tickets)."""

    query_id: str
    helpful: bool
    reason: str | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


class AuditStore:
    """In-memory audit and feedback store."""

    def __init__(self) -> None:
        self.events: list[AuditRecord] = []
        self.feedback: list[FeedbackRecord] = []

    def record_query(self, event: AuditRecord) -> None:
        self.events.append(event)

    def record_feedback(self, fb: FeedbackRecord) -> None:
        self.feedback.append(fb)
