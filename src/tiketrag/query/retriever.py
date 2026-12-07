"""Hybrid retriever combining Qdrant vector search, Neo4j traversal, and BM25+RRF reranking."""

from tiketrag.ingestion.graph_writer import GraphStore
from tiketrag.ingestion.vector_indexer import Embedder, VectorStore
from tiketrag.query.acl import validate_acl_context
from tiketrag.query.reranker import bm25_rrf_rerank
from tiketrag.schemas import EvidenceBundle, EvidenceItem, QueryPlan


class HybridRetriever:
    """Authorization-first hybrid retriever over VectorStore and GraphStore."""

    def __init__(
        self,
        graph_store: GraphStore,
        vector_store: VectorStore,
        embedder: Embedder,
        max_items: int = 5,
    ) -> None:
        self._graph = graph_store
        self._vector = vector_store
        self._embedder = embedder
        self._max_items = max_items

    def retrieve(self, plan: QueryPlan) -> EvidenceBundle:
        validate_acl_context(plan.acl_context)

        query_vec = self._embedder.embed_texts([plan.raw_question])[0]
        prio = plan.priority.value if plan.priority else None

        # If exact ticket IDs were requested, expand authorized graph neighbors
        allowed_ticket_ids: set[str] = set(plan.ticket_ids)
        for tid in plan.ticket_ids:
            neighbors = self._graph.get_neighbors(tid, acl=plan.acl_context, max_depth=1)
            for neighbor in neighbors:
                allowed_ticket_ids.add(neighbor.ticket_id)

        hits = self._vector.search_passages(
            query_vector=query_vec,
            acl=plan.acl_context,
            top_k=self._max_items * 3,
            priority=prio,
            root_cause=plan.root_cause,
            impact_area=plan.impact_area,
            ticket_ids=list(allowed_ticket_ids) if plan.ticket_ids else None,
        )

        ranked = bm25_rrf_rerank(
            query=plan.raw_question,
            hits=hits,
            intent=plan.intent,
            max_items=self._max_items,
        )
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
