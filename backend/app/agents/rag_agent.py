"""Agent 2 — Medical RAG Agent.

Searches the internal knowledge base (Qdrant hybrid search) with the analysis
queries and optional metadata filters. Generates nothing: it only returns
evidence passages with their source metadata, and reports when the knowledge
base has nothing relevant.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.rag.retriever import search_kb
from app.rag.vector_store import SearchFilters
from app.schemas.domain import AnalysisResult, Evidence


@dataclass
class RagOutput:
    evidence: list[Evidence]
    queries: list[str]
    filters: dict

    def summary(self) -> dict:
        docs = {e.document_id for e in self.evidence}
        return {
            "passages_found": len(self.evidence),
            "documents": len(docs),
            "queries": self.queries,
            "filters": {k: v for k, v in self.filters.items() if v},
            "knowledge_base_empty_for_query": not self.evidence,
        }


def build_queries(question: str, analysis: AnalysisResult, broaden: bool = False) -> list[str]:
    queries = [analysis.english_query or question]
    if question.strip() != queries[0].strip():
        queries.append(question)  # original wording (non-English KB documents)
    queries.extend(analysis.query_variants[:2])
    if broaden and analysis.keywords:
        queries.append(" ".join(analysis.keywords))
    return [q for q in dict.fromkeys(q.strip() for q in queries) if q][:4]


def run(question: str, analysis: AnalysisResult, options: dict, broaden: bool = False) -> RagOutput:
    filters = SearchFilters(
        document_ids=options.get("document_ids") or None,
        doc_types=None if broaden else (options.get("doc_types") or None),
        year_from=None if broaden else options.get("year_from"),
    )
    queries = build_queries(question, analysis, broaden)
    evidence = search_kb(queries, filters)
    return RagOutput(
        evidence=evidence,
        queries=queries,
        filters={"document_ids": filters.document_ids, "doc_types": filters.doc_types, "year_from": filters.year_from},
    )
