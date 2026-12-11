"""Qdrant vector store: collection management, upsert, hybrid search, deletion."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client import models as qm

from app.core.config import get_settings
from app.rag import embeddings

logger = logging.getLogger(__name__)

DENSE = "dense"
SPARSE = "sparse"
INDEXED_FIELDS: dict[str, qm.PayloadSchemaType] = {
    "document_id": qm.PayloadSchemaType.KEYWORD,
    "doc_type": qm.PayloadSchemaType.KEYWORD,
    "year": qm.PayloadSchemaType.INTEGER,
}


@dataclass
class SearchFilters:
    document_ids: list[str] | None = None
    doc_types: list[str] | None = None
    year_from: int | None = None
    year_to: int | None = None

    def to_qdrant(self) -> qm.Filter | None:
        must: list[qm.Condition] = []
        if self.document_ids:
            must.append(qm.FieldCondition(key="document_id", match=qm.MatchAny(any=self.document_ids)))
        if self.doc_types:
            must.append(qm.FieldCondition(key="doc_type", match=qm.MatchAny(any=self.doc_types)))
        if self.year_from or self.year_to:
            must.append(qm.FieldCondition(key="year", range=qm.Range(gte=self.year_from, lte=self.year_to)))
        return qm.Filter(must=must) if must else None


@dataclass
class SearchHit:
    chunk_id: str
    score: float
    payload: dict[str, Any]


_client_override: QdrantClient | None = None


def set_client(client: QdrantClient | None) -> None:
    """Inject a client (tests use an in-memory Qdrant)."""
    global _client_override
    _client_override = client
    get_client.cache_clear()


@lru_cache
def get_client() -> QdrantClient:
    if _client_override is not None:
        return _client_override
    return QdrantClient(url=get_settings().qdrant_url, timeout=30)


def collection_name() -> str:
    return get_settings().qdrant_collection


def ensure_collection() -> None:
    client = get_client()
    name = collection_name()
    if client.collection_exists(name):
        return
    client.create_collection(
        collection_name=name,
        vectors_config={DENSE: qm.VectorParams(size=embeddings.dense_dimension(), distance=qm.Distance.COSINE)},
        sparse_vectors_config={SPARSE: qm.SparseVectorParams(modifier=qm.Modifier.IDF)},
    )
    for field, schema in INDEXED_FIELDS.items():
        client.create_payload_index(name, field_name=field, field_schema=schema)
    logger.info("Created Qdrant collection %s", name)


def point_id(chunk_id: str) -> str:
    return str(uuid.UUID(hex=chunk_id[:32].ljust(32, "0")))


def upsert_chunks(chunks: list[dict[str, Any]], batch_size: int = 32) -> int:
    """Embed and upsert chunk payloads. Each dict needs `chunk_id` and `text`."""
    ensure_collection()
    client = get_client()
    total = 0
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        texts = [c["text"] for c in batch]
        dense = embeddings.embed_dense(texts)
        sparse = embeddings.embed_sparse(texts)
        points = [
            qm.PointStruct(id=point_id(c["chunk_id"]), vector={DENSE: d, SPARSE: s}, payload=c)
            for c, d, s in zip(batch, dense, sparse, strict=True)
        ]
        client.upsert(collection_name=collection_name(), points=points, wait=True)
        total += len(points)
    return total


def hybrid_search(query: str, limit: int, filters: SearchFilters | None = None) -> list[SearchHit]:
    """Dense + BM25 retrieval fused with Reciprocal Rank Fusion."""
    client = get_client()
    if not client.collection_exists(collection_name()):
        return []
    qfilter = filters.to_qdrant() if filters else None
    response = client.query_points(
        collection_name=collection_name(),
        prefetch=[
            qm.Prefetch(query=embeddings.embed_query_dense(query), using=DENSE, limit=limit * 3, filter=qfilter),
            qm.Prefetch(query=embeddings.embed_query_sparse(query), using=SPARSE, limit=limit * 3, filter=qfilter),
        ],
        query=qm.FusionQuery(fusion=qm.Fusion.RRF),
        limit=limit,
        with_payload=True,
    )
    return [SearchHit(chunk_id=str(p.payload.get("chunk_id")), score=float(p.score), payload=p.payload or {}) for p in response.points]


def delete_document_vectors(document_id: str) -> None:
    client = get_client()
    if not client.collection_exists(collection_name()):
        return
    client.delete(
        collection_name=collection_name(),
        points_selector=qm.FilterSelector(
            filter=qm.Filter(must=[qm.FieldCondition(key="document_id", match=qm.MatchValue(value=document_id))])
        ),
        wait=True,
    )


def count_document_vectors(document_id: str | None = None) -> int:
    client = get_client()
    if not client.collection_exists(collection_name()):
        return 0
    qfilter = (
        qm.Filter(must=[qm.FieldCondition(key="document_id", match=qm.MatchValue(value=document_id))])
        if document_id
        else None
    )
    return client.count(collection_name=collection_name(), count_filter=qfilter, exact=True).count


def health() -> dict[str, Any]:
    try:
        client = get_client()
        exists = client.collection_exists(collection_name())
        return {"reachable": True, "collection": collection_name(), "collection_exists": exists,
                "points": count_document_vectors() if exists else 0}
    except Exception as exc:  # noqa: BLE001
        return {"reachable": False, "error": str(exc)}
