"""Normalised publication model and evidence-type classification."""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field

from app.schemas.domain import Evidence, EvidenceType

# Ordered by strength of evidence: first match wins.
_PUBTYPE_RULES: list[tuple[str, EvidenceType]] = [
    ("practice guideline", "guideline"),
    ("guideline", "guideline"),
    ("consensus development conference", "guideline"),
    ("meta-analysis", "meta_analysis"),
    ("systematic review", "systematic_review"),
    ("randomized controlled trial", "rct"),
    ("clinical trial", "clinical_trial"),
    ("observational study", "observational"),
    ("comparative study", "observational"),
    ("multicenter study", "observational"),
    ("case reports", "case_report"),
    ("preprint", "preprint"),
    ("review", "review"),
]


def classify_publication_types(pub_types: list[str], title: str = "") -> EvidenceType:
    lowered = [p.lower() for p in pub_types]
    for needle, label in _PUBTYPE_RULES:
        if any(needle in p for p in lowered):
            return label
    t = title.lower()
    if "systematic review" in t:
        return "systematic_review"
    if "meta-analysis" in t:
        return "meta_analysis"
    # Strict: "guideline-directed therapy" is not a guideline.
    if re.search(r"(practice guideline|guidelines? (on|for)\b|\bguidelines? \d{4}|recommendations (on|for)\b)", t):
        return "guideline"
    if "randomized" in t or "randomised" in t:
        return "rct"
    return "other"


class Publication(BaseModel):
    source: str  # pubmed | europepmc
    title: str
    abstract: str = ""
    authors: list[str] = Field(default_factory=list)
    journal: str | None = None
    year: int | None = None
    publication_date: str | None = None
    pmid: str | None = None
    pmcid: str | None = None
    doi: str | None = None
    url: str | None = None
    publication_types: list[str] = Field(default_factory=list)
    evidence_type: EvidenceType = "other"
    is_open_access: bool = False
    license: str | None = None

    def key(self) -> str:
        if self.pmid:
            return f"pmid:{self.pmid}"
        if self.doi:
            return f"doi:{self.doi.lower()}"
        return f"title:{self.title.lower()[:120]}"

    def to_evidence(self, outdated_after_years: int) -> Evidence:
        current_year = date.today().year
        return Evidence(
            source_type="pubmed" if self.source == "pubmed" else "europepmc",
            title=self.title,
            passage=self.abstract,
            url=self.url,
            year=self.year,
            authors=self.authors,
            journal=self.journal,
            pmid=self.pmid,
            pmcid=self.pmcid,
            doi=self.doi,
            evidence_type=self.evidence_type,
            publication_types=self.publication_types,
            verification_level="abstract" if self.abstract else "metadata_only",
            is_outdated=bool(self.year and current_year - self.year > outdated_after_years),
            license=self.license,
        )


def merge_publications(groups: list[list[Publication]]) -> list[Publication]:
    """Interleave results from several sources and drop duplicates (PMID/DOI/title)."""
    seen: dict[str, Publication] = {}
    order: list[str] = []
    max_len = max((len(g) for g in groups), default=0)
    for i in range(max_len):
        for group in groups:
            if i >= len(group):
                continue
            pub = group[i]
            key = pub.key()
            alt = f"doi:{pub.doi.lower()}" if pub.doi else None
            existing_key = key if key in seen else (alt if alt and alt in seen else None)
            if existing_key:
                existing = seen[existing_key]
                # keep the richer record (prefer the one with an abstract)
                if not existing.abstract and pub.abstract:
                    seen[existing_key] = pub
                continue
            seen[key] = pub
            order.append(key)
    return [seen[k] for k in order]
