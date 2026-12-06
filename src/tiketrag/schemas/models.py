"""Canonical Pydantic v2 domain contracts shared across Ingestion and Query streams."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator


class Priority(StrEnum):
    """Standardized ticket priority levels."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class EdgeType(StrEnum):
    """Typed inter-ticket relationships."""

    CLONE_FROM = "CLONE_FROM"
    CLONE_TO = "CLONE_TO"
    SIMILAR_TO = "SIMILAR_TO"
    BLOCKS = "BLOCKS"
    DUPLICATES = "DUPLICATES"


class SectionType(StrEnum):
    """Normalized intra-ticket section categories."""

    DESCRIPTION = "description"
    FIELDS = "fields"
    COMMENT = "comment"
    REPRODUCTION_STEPS = "reproduction_steps"


class QueryIntent(StrEnum):
    """Supported user question intents."""

    REPRODUCTION_STEPS = "reproduction_steps"
    ROOT_CAUSE = "root_cause"
    COMMENTS = "comments"
    SUMMARY = "summary"
    GENERAL = "general"
    UNKNOWN = "unknown"


class ACLScope(BaseModel):
    """Source-derived access control scope attached to a ticket."""

    tenant_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    allowed_groups: list[str] = Field(min_length=1)
    visibility: str = Field(default="internal")


class ACLContext(BaseModel):
    """Authenticated caller identity and group memberships."""

    user_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    groups: list[str] = Field(default_factory=list)


class TicketDescription(BaseModel):
    """Ticket description node."""

    node_id: str = Field(min_length=1)
    text: str


class TicketFields(BaseModel):
    """Structured ticket metadata fields."""

    priority: Priority | None = None
    status: str = Field(min_length=1)
    root_cause: str | None = None
    impact_area: str | None = None
    extra: dict[str, str] = Field(default_factory=dict)


class TicketComment(BaseModel):
    """Individual ticket comment node."""

    comment_id: str = Field(min_length=1)
    author_id: str = Field(min_length=1)
    created_at: datetime
    body: str
    visibility: str = Field(default="internal")


class ReproductionStep(BaseModel):
    """Ordered reproduction step node."""

    step_number: int = Field(ge=1)
    instruction: str = Field(min_length=1)
    expected_outcome: str | None = None


class TicketEdge(BaseModel):
    """Directed inter-ticket relationship edge."""

    edge_type: EdgeType
    target_ticket_id: str = Field(min_length=1)
    inferred: bool = False
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _validate_inferred_confidence(self) -> "TicketEdge":
        if self.inferred and self.confidence is None:
            raise ValueError("Inferred edges must include a confidence score.")
        return self


class TicketTree(BaseModel):
    """Canonical normalized intra-ticket tree and its explicit edges."""

    ticket_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    source_version: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: TicketDescription | None = None
    fields: TicketFields
    comments: list[TicketComment] = Field(default_factory=list)
    reproduction_steps: list[ReproductionStep] = Field(default_factory=list)
    edges: list[TicketEdge] = Field(default_factory=list)
    acl: ACLScope
    deleted: bool = False


class QueryPlan(BaseModel):
    """Validated query extraction and authorization plan."""

    query_id: str = Field(min_length=1)
    raw_question: str
    acl_context: ACLContext
    ticket_ids: list[str] = Field(default_factory=list)
    priority: Priority | None = None
    root_cause: str | None = None
    impact_area: str | None = None
    intent: QueryIntent = QueryIntent.GENERAL
    ambiguous_fields: list[str] = Field(default_factory=list)

    @field_validator("raw_question")
    @classmethod
    def _non_blank_question(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("raw_question cannot be empty or whitespace.")
        return stripped


class EvidenceItem(BaseModel):
    """Single authorized passage retrieved from vector/graph stores."""

    passage_id: str = Field(min_length=1)
    ticket_id: str = Field(min_length=1)
    section: SectionType
    section_ref: str = Field(min_length=1)
    text: str = Field(min_length=1)
    source_version: str = Field(min_length=1)
    timestamp: datetime | None = None
    score: float = Field(ge=0.0)


class EvidenceBundle(BaseModel):
    """Bounded, authorized evidence passed to the read-only answer model."""

    query_id: str = Field(min_length=1)
    items: list[EvidenceItem] = Field(default_factory=list)


class Citation(BaseModel):
    """Traceable reference to a retrieved evidence passage."""

    ticket_id: str = Field(min_length=1)
    section_ref: str = Field(min_length=1)
    passage_id: str = Field(min_length=1)


class CitedAnswer(BaseModel):
    """Final grounded response returned to the caller."""

    answer: str = Field(min_length=1)
    citations: list[Citation] = Field(default_factory=list)
    abstained: bool = False
    abstention_reason: str | None = None
    has_conflict: bool = False
    model_version: str = Field(min_length=1)
    index_version: str = Field(min_length=1)


def validate_citations_against_bundle(answer: CitedAnswer, bundle: EvidenceBundle) -> bool:
    """Verify every citation in CitedAnswer resolves to an item in EvidenceBundle."""
    if answer.abstained:
        return True
    if not answer.citations:
        return False

    valid_keys = {(item.passage_id, item.ticket_id, item.section_ref) for item in bundle.items}
    return all((c.passage_id, c.ticket_id, c.section_ref) in valid_keys for c in answer.citations)
