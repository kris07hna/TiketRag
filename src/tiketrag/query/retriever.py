"""Hybrid retriever combining Qdrant vector search, exact filters, and Neo4j traversal."""

from tiketrag.ingestion.graph_writer import GraphStore
from tiketrag.ingestion.vector_indexer import Embedder, VectorHit, VectorStore
from tiketrag.query.acl import validate_acl_context
from tiketrag.schemas import EvidenceBundle, EvidenceItem, QueryIntent, QueryPlan, SectionType


class HybridRetriever:
    """Authorization-first hybrid retriever over VectorStore and GraphStore."""

    def __init__(
        self,
        graph_store: GraphStore,
        vector_store: VectorStore,
        embedder: Embedder,
        max_items: int = 8,
    ) -> None:
        self._graph = graph_store
        self._vector = vector_store
        self._embedder = embedder
        self._max_items = max_items

    def retrieve(self, plan: QueryPlan) -> EvidenceBundle:
        validate_acl_context(plan.acl_context)

        query_vec = self._embedder.embed_texts([plan.raw_question])[0]
        prio = plan.priority.value if plan.priority else None

        hits = self._vector.search_passages(
            query_vector=query_vec,
            acl=plan.acl_context,
            top_k=self._max_items * 2,
            priority=prio,
            root_cause=plan.root_cause,
            impact_area=plan.impact_area,
        )

        # If exact ticket IDs were requested, expand authorized graph neighbors
        allowed_ticket_ids: set[str] = set(plan.ticket_ids)
        for tid in plan.ticket_ids:
            neighbors = self._graph.get_neighbors(tid, acl=plan.acl_context, max_depth=1)
            for neighbor in neighbors:
                allowed_ticket_ids.add(neighbor.ticket_id)

        # Filter to exact ticket_ids + neighbors when ticket_ids are specified
        if plan.ticket_ids:
            hits = [h for h in hits if h.ticket_id in allowed_ticket_ids]

        ranked = _rank_and_dedup(hits, plan.intent, self._max_items)
        items = [
            EvidenceItem(
                passage_id=h.passage_id,
                ticket_id=h.ticket_id,
                section=h.section,
                section_ref=h.section_ref,
                text=h.text,
                source_version=h.source_version,
                score=h.score,
            )
            for h in ranked
        ]
        return EvidenceBundle(query_id=plan.query_id, items=items)


_INTENT_SECTION_BONUS: dict[tuple[QueryIntent, SectionType], float] = {
    (QueryIntent.REPRODUCTION_STEPS, SectionType.REPRODUCTION_STEPS): 0.25,
    (QueryIntent.COMMENTS, SectionType.COMMENT): 0.20,
    (QueryIntent.ROOT_CAUSE, SectionType.FIELDS): 0.20,
}


def _rank_and_dedup(hits: list[VectorHit], intent: QueryIntent, max_items: int) -> list[VectorHit]:
    seen: set[str] = set()
    scored: list[tuple[float, VectorHit]] = []
    for hit in hits:
        if hit.passage_id in seen:
            continue
        seen.add(hit.passage_id)
        bonus = _INTENT_SECTION_BONUS.get((intent, hit.section), 0.0)
        scored.append((hit.score + bonus, hit))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in scored[:max_items]]
