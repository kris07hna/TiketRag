"""Tests for ACL-scoped query cache and exact-lookup hybrid fast path (PRD R-10)."""

from tiketrag.query.cache import ACLScopedQueryCache
from tiketrag.query.generator import AnswerModel, GroundedAnswerGenerator
from tiketrag.query.parser import QueryParser
from tiketrag.schemas import (
    ACLContext,
    Citation,
    CitedAnswer,
    EvidenceBundle,
    EvidenceItem,
    QueryPlan,
    SectionType,
)


class _CountingSlowModel:
    model_version = "slow-llm"

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, plan: QueryPlan, bundle: EvidenceBundle) -> CitedAnswer:
        self.calls += 1
        item = bundle.items[0]
        return CitedAnswer(
            answer=f"LLM answer [{item.ticket_id} § {item.section_ref}].",
            citations=[
                Citation(
                    ticket_id=item.ticket_id,
                    section_ref=item.section_ref,
                    passage_id=item.passage_id,
                )
            ],
            abstained=False,
            model_version=self.model_version,
            index_version="v1",
        )


def test_acl_scoped_cache_prevents_cross_group_leakage() -> None:
    cache = ACLScopedQueryCache(max_size=16)
    acl_payments = ACLContext(user_id="u1", tenant_id="acme", groups=["payments-eng"])
    acl_billing = ACLContext(user_id="u2", tenant_id="acme", groups=["billing-eng"])

    ans = CitedAnswer(
        answer="Cached answer",
        citations=[],
        abstained=True,
        model_version="v1",
        index_version="v1",
    )
    cache.put(acl_payments, "What happened in TKT-101?", ans)

    # Same group (even with extra whitespace/case) hits cache
    assert cache.get(acl_payments, "  what happened in tkt-101? ") is ans
    # Different group NEVER gets cache hit
    assert cache.get(acl_billing, "What happened in TKT-101?") is None

    cache.invalidate_all()
    assert cache.get(acl_payments, "What happened in TKT-101?") is None


def test_hybrid_fast_path_bypasses_llm_for_exact_ticket_lookups() -> None:
    slow_model: AnswerModel = _CountingSlowModel()
    generator = GroundedAnswerGenerator(model=slow_model, fast_path=True)
    parser = QueryParser()
    acl = ACLContext(user_id="u1", tenant_id="acme", groups=["payments-eng"])

    plan = parser.parse("Q-1", "What is the root cause of TKT-101?", acl)
    bundle = EvidenceBundle(
        query_id="Q-1",
        items=[
            EvidenceItem(
                passage_id="P-1",
                ticket_id="TKT-101",
                section=SectionType.FIELDS,
                section_ref="Fields",
                text="Root Cause: Gateway pool exhaustion",
                source_version="v1",
                score=0.95,
            )
        ],
    )

    ans = generator.answer(plan, bundle)
    assert ans.abstained is False
    assert slow_model.calls == 0  # type: ignore[attr-defined]
