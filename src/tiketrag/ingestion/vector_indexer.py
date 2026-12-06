"""Embedding providers and Qdrant/InMemory vector indexers with ACL payload filters."""

import hashlib
import math
import re
import uuid
from dataclasses import dataclass
from typing import Protocol

import httpx
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    PointStruct,
    VectorParams,
)

from tiketrag.schemas import ACLContext, SectionType


@dataclass
class PassageRecord:
    """Versioned searchable passage mapped to a graph/source ticket node."""

    passage_id: str
    ticket_id: str
    tenant_id: str
    project_id: str
    section: SectionType
    section_ref: str
    text: str
    source_version: str
    allowed_groups: list[str]
    priority: str | None = None
    root_cause: str | None = None
    impact_area: str | None = None
    embedding_model: str = "nomic-embed-text"
    index_version: str = "v1"


@dataclass
class VectorHit:
    """Single authorized vector search result."""

    passage_id: str
    ticket_id: str
    section: SectionType
    section_ref: str
    text: str
    source_version: str
    score: float


class Embedder(Protocol):
    """Protocol for text embedding models."""

    model_name: str

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class DeterministicTestEmbedder:
    """Lightweight deterministic embedder for offline tests (no external model server)."""

    def __init__(self, dim: int = 64, model_name: str = "deterministic-test") -> None:
        self._dim = dim
        self.model_name = model_name

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self._dim
            tokens = re.findall(r"[a-z0-9]+", text.lower())
            for token in tokens:
                digest = hashlib.sha256(token.encode("utf-8")).digest()
                idx = int.from_bytes(digest[:2], "big") % self._dim
                vec[idx] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


class OllamaEmbedder:
    """Local Ollama embedding client."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model_name: str = "nomic-embed-text",
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self.model_name = model_name
        self._client = client

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=30.0, trust_env=False)
        try:
            resp = client.post(
                f"{self._base_url}/api/embed",
                json={"model": self.model_name, "input": texts},
            )
            resp.raise_for_status()
            data = resp.json()
            embeddings: list[list[float]] = data["embeddings"]
            return embeddings
        finally:
            if owns_client:
                client.close()


class LocalAIEmbedder:
    """OpenAI-compatible LocalAI embedding client (/v1/embeddings)."""

    def __init__(
        self,
        base_url: str = "http://localhost:8080",
        model_name: str = "nomic-embed-text",
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self.model_name = model_name
        self._client = client

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=30.0, trust_env=False)
        try:
            resp = client.post(
                f"{self._base_url}/v1/embeddings",
                json={"model": self.model_name, "input": texts},
            )
            resp.raise_for_status()
            items = sorted(resp.json()["data"], key=lambda item: int(item["index"]))
            return [list(item["embedding"]) for item in items]
        finally:
            if owns_client:
                client.close()


class VectorStore(Protocol):
    """Protocol for ACL-aware passage vector storage."""

    def upsert_passages(
        self, passages: list[PassageRecord], vectors: list[list[float]]
    ) -> None: ...
    def delete_ticket_passages(self, ticket_id: str) -> None: ...
    def search_passages(
        self,
        query_vector: list[float],
        acl: ACLContext,
        top_k: int = 5,
        priority: str | None = None,
        root_cause: str | None = None,
        impact_area: str | None = None,
        ticket_ids: list[str] | None = None,
    ) -> list[VectorHit]: ...


class InMemoryVectorStore:
    """In-memory vector store enforcing tenant, group ACL, and structured filters."""

    def __init__(self) -> None:
        self._records: dict[str, tuple[PassageRecord, list[float]]] = {}

    def upsert_passages(self, passages: list[PassageRecord], vectors: list[list[float]]) -> None:
        for passage, vec in zip(passages, vectors, strict=True):
            self._records[passage.passage_id] = (passage, vec)

    def delete_ticket_passages(self, ticket_id: str) -> None:
        to_delete = [pid for pid, (rec, _) in self._records.items() if rec.ticket_id == ticket_id]
        for pid in to_delete:
            del self._records[pid]

    def search_passages(
        self,
        query_vector: list[float],
        acl: ACLContext,
        top_k: int = 5,
        priority: str | None = None,
        root_cause: str | None = None,
        impact_area: str | None = None,
        ticket_ids: list[str] | None = None,
    ) -> list[VectorHit]:
        scored: list[VectorHit] = []
        caller_groups = set(acl.groups)
        allowed_tids = set(ticket_ids) if ticket_ids else None
        for rec, vec in self._records.values():
            if rec.tenant_id != acl.tenant_id:
                continue
            if not (set(rec.allowed_groups) & caller_groups):
                continue
            if allowed_tids is not None and rec.ticket_id not in allowed_tids:
                continue
            if priority and rec.priority != priority:
                continue
            if root_cause and (rec.root_cause or "").lower() != root_cause.lower():
                continue
            if impact_area and (rec.impact_area or "").lower() != impact_area.lower():
                continue

            sim = max(0.0, _cosine_similarity(query_vector, vec))
            scored.append(
                VectorHit(
                    passage_id=rec.passage_id,
                    ticket_id=rec.ticket_id,
                    section=rec.section,
                    section_ref=rec.section_ref,
                    text=rec.text,
                    source_version=rec.source_version,
                    score=sim,
                )
            )
        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:top_k]


class QdrantVectorIndexer:
    """Qdrant vector store with versioned collections and ACL payload filters."""

    def __init__(self, url: str, collection_name: str, vector_size: int = 768) -> None:
        self._client = QdrantClient(url=url)
        self._collection = collection_name
        self._vector_size = vector_size

    def ensure_collection(self) -> None:
        collections = {c.name for c in self._client.get_collections().collections}
        if self._collection not in collections:
            self._client.create_collection(
                collection_name=self._collection,
                vectors_config=VectorParams(size=self._vector_size, distance=Distance.COSINE),
            )

    def upsert_passages(self, passages: list[PassageRecord], vectors: list[list[float]]) -> None:
        if not passages:
            return
        self.ensure_collection()
        points = [
            PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, p.passage_id)),
                vector=vec,
                payload={
                    "passage_id": p.passage_id,
                    "ticket_id": p.ticket_id,
                    "tenant_id": p.tenant_id,
                    "project_id": p.project_id,
                    "section": p.section.value,
                    "section_ref": p.section_ref,
                    "text": p.text,
                    "source_version": p.source_version,
                    "allowed_groups": p.allowed_groups,
                    "priority": p.priority,
                    "root_cause": p.root_cause,
                    "impact_area": p.impact_area,
                    "embedding_model": p.embedding_model,
                    "index_version": p.index_version,
                },
            )
            for p, vec in zip(passages, vectors, strict=True)
        ]
        self._client.upsert(collection_name=self._collection, points=points)

    def delete_ticket_passages(self, ticket_id: str) -> None:
        self._client.delete(
            collection_name=self._collection,
            points_selector=Filter(
                must=[FieldCondition(key="ticket_id", match=MatchValue(value=ticket_id))]
            ),
        )

    def search_passages(
        self,
        query_vector: list[float],
        acl: ACLContext,
        top_k: int = 5,
        priority: str | None = None,
        root_cause: str | None = None,
        impact_area: str | None = None,
        ticket_ids: list[str] | None = None,
    ) -> list[VectorHit]:
        must_filters: list[FieldCondition] = [
            FieldCondition(key="tenant_id", match=MatchValue(value=acl.tenant_id)),
            FieldCondition(key="allowed_groups", match=MatchAny(any=acl.groups)),
        ]
        if ticket_ids:
            must_filters.append(FieldCondition(key="ticket_id", match=MatchAny(any=ticket_ids)))
        if priority:
            must_filters.append(FieldCondition(key="priority", match=MatchValue(value=priority)))
        if root_cause:
            must_filters.append(
                FieldCondition(key="root_cause", match=MatchValue(value=root_cause))
            )
        if impact_area:
            must_filters.append(
                FieldCondition(key="impact_area", match=MatchValue(value=impact_area))
            )

        res = self._client.query_points(
            collection_name=self._collection,
            query=query_vector,
            query_filter=Filter(must=must_filters),  # type: ignore[arg-type]
            limit=top_k,
        )
        hits: list[VectorHit] = []
        for point in res.points:
            payload = point.payload or {}
            hits.append(
                VectorHit(
                    passage_id=str(payload["passage_id"]),
                    ticket_id=str(payload["ticket_id"]),
                    section=SectionType(str(payload["section"])),
                    section_ref=str(payload["section_ref"]),
                    text=str(payload["text"]),
                    source_version=str(payload["source_version"]),
                    score=float(point.score),
                )
            )
        return hits


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a)) or 1.0
    norm_b = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (norm_a * norm_b)
