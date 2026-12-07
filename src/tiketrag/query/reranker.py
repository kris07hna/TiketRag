"""CPU-efficient BM25 + Reciprocal Rank Fusion (RRF) reranker for hybrid RAG."""

import math
import re
from collections import Counter

from tiketrag.ingestion.vector_indexer import VectorHit
from tiketrag.schemas import QueryIntent, SectionType

_TOKEN_RE = re.compile(r"[a-z0-9_-]+")

_INTENT_SECTION_BONUS: dict[tuple[QueryIntent, SectionType], float] = {
    (QueryIntent.REPRODUCTION_STEPS, SectionType.REPRODUCTION_STEPS): 0.02,
    (QueryIntent.COMMENTS, SectionType.COMMENT): 0.015,
    (QueryIntent.ROOT_CAUSE, SectionType.FIELDS): 0.015,
}


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def bm25_rrf_rerank(
    query: str,
    hits: list[VectorHit],
    intent: QueryIntent,
    max_items: int,
    rrf_k: int = 60,
) -> list[VectorHit]:
    """Deduplicate and fuse vector rank with BM25 lexical rank via RRF."""
    if not hits:
        return []

    deduped: list[VectorHit] = []
    seen: set[str] = set()
    for hit in hits:
        if hit.passage_id not in seen:
            seen.add(hit.passage_id)
            deduped.append(hit)

    q_tokens = set(_tokenize(query))
    if not q_tokens:
        return deduped[:max_items]

    # Compute IDF across retrieved candidates
    doc_tokens = [_tokenize(h.text) for h in deduped]
    n_docs = len(deduped)
    df: Counter[str] = Counter()
    for toks in doc_tokens:
        for tok in set(toks):
            if tok in q_tokens:
                df[tok] += 1

    avg_dl = sum(len(t) for t in doc_tokens) / max(1, n_docs)
    k1 = 1.5
    b = 0.75

    bm25_scores: list[tuple[int, float]] = []
    for idx, toks in enumerate(doc_tokens):
        tf = Counter(toks)
        dl = len(toks)
        score = 0.0
        for tok in q_tokens:
            freq = tf.get(tok, 0)
            if freq == 0:
                continue
            idf = math.log(1.0 + (n_docs - df[tok] + 0.5) / (df[tok] + 0.5))
            denom = freq + k1 * (1.0 - b + b * dl / max(1.0, avg_dl))
            score += idf * (freq * (k1 + 1.0)) / denom
        bm25_scores.append((idx, score))

    bm25_score_map = dict(bm25_scores)
    bm25_order = sorted(bm25_scores, key=lambda pair: pair[1], reverse=True)
    bm25_rank = {idx: rank for rank, (idx, _) in enumerate(bm25_order)}

    # Vector hits are already ordered by vector similarity
    fused: list[tuple[float, VectorHit]] = []
    for vec_rank, hit in enumerate(deduped):
        rrf_score = 1.0 / (rrf_k + vec_rank + 1)
        if bm25_score_map[vec_rank] > 0.0:
            rrf_score += 1.2 / (rrf_k + bm25_rank[vec_rank] + 1)
        rrf_score += _INTENT_SECTION_BONUS.get((intent, hit.section), 0.0)
        fused.append((rrf_score, hit))

    fused.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in fused[:max_items]]
