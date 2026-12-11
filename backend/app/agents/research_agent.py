"""Agent 3 — Medical Research Agent.

Queries official scientific APIs (NCBI PubMed E-utilities and Europe PMC REST)
in parallel, deduplicates results and converts them to evidence. Each source
fails independently: one API being down does not stop the workflow.

WHO / NIH material is integrated through curated knowledge-base ingestion
(they offer no general-purpose search API suitable for live querying).
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date

from app.core.config import get_settings
from app.research import europepmc, pubmed
from app.research.publication import Publication, merge_publications
from app.schemas.domain import AnalysisResult, Evidence

logger = logging.getLogger(__name__)


@dataclass
class ResearchOutput:
    evidence: list[Evidence]
    query: str
    per_source: dict[str, int] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    without_abstract: int = 0

    def summary(self) -> dict:
        return {
            "publications_with_abstract": len(self.evidence),
            "skipped_without_abstract": self.without_abstract,
            "per_source": self.per_source,
            "query": self.query,
            "source_errors": self.errors,
        }


def build_query(analysis: AnalysisResult, broaden: bool = False) -> str:
    if broaden and analysis.keywords:
        return " ".join(analysis.keywords[:5])
    return analysis.english_query


def search_publications(query: str, year_from: int | None = None, max_results: int | None = None) -> tuple[list[Publication], dict[str, int], dict[str, str]]:
    """Search both sources in parallel. Returns (merged publications, counts, errors)."""
    n = max_results or get_settings().research_max_results
    pm_term = query
    epmc_query = query
    if year_from:
        pm_term = f"({query}) AND (\"{year_from}\"[dp] : \"{date.today().year}\"[dp])"
        epmc_query = f"({query}) AND PUB_YEAR:[{year_from} TO {date.today().year}]"

    results: dict[str, list[Publication]] = {}
    errors: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {
            "pubmed": pool.submit(pubmed.search, pm_term, n),
            "europepmc": pool.submit(europepmc.search, epmc_query, n),
        }
        for name, fut in futures.items():
            try:
                results[name] = fut.result()
            except Exception as exc:  # noqa: BLE001 - each source fails independently
                logger.warning("%s search failed: %s", name, exc)
                errors[name] = str(exc)[:300]
                results[name] = []
    merged = merge_publications([results["pubmed"], results["europepmc"]])
    return merged, {k: len(v) for k, v in results.items()}, errors


def run(analysis: AnalysisResult, options: dict, broaden: bool = False) -> ResearchOutput:
    settings = get_settings()
    query = build_query(analysis, broaden)
    pubs, counts, errors = search_publications(query, None if broaden else options.get("year_from"))
    evidence = [p.to_evidence(settings.outdated_after_years) for p in pubs if p.abstract]
    return ResearchOutput(
        evidence=evidence,
        query=query,
        per_source=counts,
        errors=errors,
        without_abstract=sum(1 for p in pubs if not p.abstract),
    )
