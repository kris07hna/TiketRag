"""Deterministic ID/filter parser and schema-validated query planner."""

import re

from tiketrag.query.acl import validate_acl_context
from tiketrag.schemas import ACLContext, Priority, QueryIntent, QueryPlan

_TICKET_ID_RE = re.compile(r"\b([A-Z][A-Z0-9_-]{1,15}-\d+)\b")
_ROOT_CAUSE_RE = re.compile(r"root_cause\s*[:=]\s*([A-Za-z0-9 _-]+)", re.IGNORECASE)
_IMPACT_RE = re.compile(r"impact(?:_area)?\s*[:=]\s*([A-Za-z0-9 _-]+)", re.IGNORECASE)

_INTENT_KEYWORDS: list[tuple[QueryIntent, tuple[str, ...]]] = [
    (QueryIntent.REPRODUCTION_STEPS, ("reproduce", "reproduction", "repro", "steps to")),
    (QueryIntent.ROOT_CAUSE, ("root cause", "why did", "cause of", "caused by")),
    (QueryIntent.COMMENTS, ("comment", "discussion", "said", "notes")),
    (QueryIntent.SUMMARY, ("summarize", "summary", "overview", "what happened")),
]


class QueryParser:
    """Parses user questions into a validated QueryPlan without trusting raw input."""

    def parse(self, query_id: str, question: str, acl: ACLContext) -> QueryPlan:
        validate_acl_context(acl)

        ticket_ids = list(dict.fromkeys(_TICKET_ID_RE.findall(question)))
        lowered = question.lower()

        matched_priorities = [p for p in Priority if re.search(rf"\b{p.value}\b", lowered)]
        ambiguous_fields: list[str] = []
        priority: Priority | None = None
        if len(matched_priorities) == 1:
            priority = matched_priorities[0]
        elif len(matched_priorities) > 1:
            ambiguous_fields.append("priority")

        root_cause_match = _ROOT_CAUSE_RE.search(question)
        root_cause = root_cause_match.group(1).strip() if root_cause_match else None

        impact_match = _IMPACT_RE.search(question)
        impact_area = impact_match.group(1).strip() if impact_match else None

        intent = QueryIntent.GENERAL
        for candidate_intent, keywords in _INTENT_KEYWORDS:
            if any(kw in lowered for kw in keywords):
                intent = candidate_intent
                break

        return QueryPlan(
            query_id=query_id,
            raw_question=question,
            acl_context=acl,
            ticket_ids=ticket_ids,
            priority=priority,
            root_cause=root_cause,
            impact_area=impact_area,
            intent=intent,
            ambiguous_fields=ambiguous_fields,
        )
