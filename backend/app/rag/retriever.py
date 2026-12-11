"""Knowledge-base retrieval returning normalised `Evidence` objects."""

from __future__ import annotations

from datetime import date

from app.core.config import get_settings
from app.rag import embeddings, vector_store
from app.rag.vector_store import SearchFilters
from app.schemas.domain import Evidence, EvidenceType

DOC_TYPE_TO_EVIDENCE: dict[str, EvidenceType] = {
    "guideline": "guideline",
    "systematic_review": "systematic_review",
    "review": "review",
    "rct": "rct",
    "textbook": "textbook",
    "fact_sheet": "guideline",
    "article": "other",
    "other": "other",
}


def _hit_to_evidence(hit: vector_store.SearchHit) -> Evidence:
    p = hit.payload
    year = p.get("year")
    settings = get_settings()
    return Evidence(
        source_type="kb",
        title=p.get("title") or "Untitled document",
        passage=p.get("text") or "",
        url=p.get("source_url"),
        year=year,
        document_id=p.get("document_id"),
        chunk_id=p.get("chunk_id"),
        page_start=p.get("page_start"),
        page_end=p.get("page_end"),
        section=p.get("section"),
        evidence_type=DOC_TYPE_TO_EVIDENCE.get(p.get("doc_type") or "other", "other"),
        verification_level="full_text_passage",
        retrieval_score=hit.score,
        is_outdated=bool(year and date.today().year - year > settings.outdated_after_years),
        license=p.get("license"),
        journal=p.get("source"),
    )


def search_kb(queries: list[str], filters: SearchFilters | None = None, top_k: int | None = None) -> list[Evidence]:
    """Run hybrid search for each query variant and merge (max fused score per chunk)."""
    k = top_k or get_settings().rag_top_k
    best: dict[str, Evidence] = {}
    for query in [q for q in dict.fromkeys(queries) if q.strip()]:
        for hit in vector_store.hybrid_search(query, limit=k, filters=filters):
            ev = _hit_to_evidence(hit)
            current = best.get(hit.chunk_id)
            if current is None or (ev.retrieval_score or 0) > (current.retrieval_score or 0):
                best[hit.chunk_id] = ev
    return sorted(best.values(), key=lambda e: e.retrieval_score or 0, reverse=True)[: k * 2]


def rerank_evidence(query: str, evidence: list[Evidence]) -> list[Evidence]:
    """Score (query, passage) pairs with the cross-encoder; returns sorted copies with rerank_score in [0,1]."""
    import math

    if not evidence:
        return []
    texts = [f"{e.title}. {e.passage[:1500]}" for e in evidence]
    scores = embeddings.rerank(query, texts)
    ranked = []
    for ev, logit in zip(evidence, scores, strict=True):
        ranked.append(ev.model_copy(update={"rerank_score": round(1 / (1 + math.exp(-logit)), 4)}))
    return sorted(ranked, key=lambda e: e.rerank_score or 0, reverse=True)
