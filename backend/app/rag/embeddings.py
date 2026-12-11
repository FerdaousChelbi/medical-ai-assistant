"""Embedding and reranking models (fastembed — ONNX runtime, CPU friendly).

* Dense:  semantic similarity (default BAAI/bge-small-en-v1.5, 384 dims)
* Sparse: BM25 term weights — exact matching for drug names, acronyms, genes
* Cross-encoder reranker: rescoring of (query, passage) pairs

Models are loaded lazily once per process and cached on disk in
MODEL_CACHE_DIR (kept off the system drive).
"""

from __future__ import annotations

import threading
from functools import lru_cache

from qdrant_client import models as qm

from app.core.config import get_settings

_lock = threading.Lock()


@lru_cache
def _dense_model():
    from fastembed import TextEmbedding

    s = get_settings()
    s.model_cache_dir.mkdir(parents=True, exist_ok=True)
    return TextEmbedding(model_name=s.embedding_model, cache_dir=str(s.model_cache_dir))


@lru_cache
def _sparse_model():
    from fastembed import SparseTextEmbedding

    s = get_settings()
    return SparseTextEmbedding(model_name=s.sparse_model, cache_dir=str(s.model_cache_dir))


@lru_cache
def _reranker():
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    s = get_settings()
    return TextCrossEncoder(model_name=s.reranker_model, cache_dir=str(s.model_cache_dir))


def dense_dimension() -> int:
    with _lock:
        return len(next(iter(_dense_model().embed(["dimension probe"]))))


def embed_dense(texts: list[str]) -> list[list[float]]:
    with _lock:
        return [vec.tolist() for vec in _dense_model().embed(texts, batch_size=16)]


def embed_query_dense(text: str) -> list[float]:
    with _lock:
        return next(iter(_dense_model().query_embed(text))).tolist()


def embed_sparse(texts: list[str]) -> list[qm.SparseVector]:
    with _lock:
        return [
            qm.SparseVector(indices=e.indices.tolist(), values=e.values.tolist())
            for e in _sparse_model().embed(texts, batch_size=32)
        ]


def embed_query_sparse(text: str) -> qm.SparseVector:
    with _lock:
        e = next(iter(_sparse_model().query_embed(text)))
        return qm.SparseVector(indices=e.indices.tolist(), values=e.values.tolist())


def rerank(query: str, passages: list[str]) -> list[float]:
    """Return a relevance score per passage (higher = more relevant; logits, unbounded)."""
    if not passages:
        return []
    with _lock:
        return [float(s) for s in _reranker().rerank(query, passages, batch_size=8)]


def warm_up() -> None:
    """Load all models once (downloads on first run)."""
    embed_dense(["warm up"])
    embed_sparse(["warm up"])
    rerank("warm up", ["warm up"])
