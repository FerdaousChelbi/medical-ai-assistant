"""Scientific research use cases: direct literature search and publication comparison."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.research_agent import search_publications
from app.core.exceptions import NotFoundError, ValidationFailedError
from app.llm.prompts import COMPARISON_SYSTEM, evidence_block
from app.llm.provider import invoke_structured, resolve_provider
from app.models.entities import ResearchSession
from app.research.publication import Publication


def search(db: Session, query: str, max_results: int, year_from: int | None) -> ResearchSession:
    query = query.strip()
    if len(query) < 3:
        raise ValidationFailedError("Query must contain at least 3 characters.")
    pubs, counts, errors = search_publications(query, year_from, max_results)
    if errors and len(errors) == 2:
        raise ValidationFailedError("Both PubMed and Europe PMC are unreachable: " + "; ".join(errors.values()))
    session = ResearchSession(
        query=query,
        sources=[k for k in counts if k not in errors],
        result_count=len(pubs),
        results=[p.model_dump() for p in pubs],
    )
    db.add(session)
    db.flush()
    session.__dict__["source_errors"] = errors
    return session


def list_sessions(db: Session, limit: int = 30) -> list[ResearchSession]:
    return list(db.scalars(select(ResearchSession).order_by(ResearchSession.created_at.desc()).limit(limit)))


def get_session(db: Session, session_id: uuid.UUID) -> ResearchSession:
    s = db.get(ResearchSession, session_id)
    if s is None:
        raise NotFoundError("Research session not found.")
    return s


class _AspectValue(BaseModel):
    ref: str
    finding: str


class _Aspect(BaseModel):
    aspect: str
    values: list[_AspectValue] = Field(default_factory=list)


class _ComparisonLLM(BaseModel):
    aspects: list[_Aspect] = Field(default_factory=list)
    agreements: list[str] = Field(default_factory=list)
    disagreements: list[str] = Field(default_factory=list)
    summary: str = ""


def compare(db: Session, session_id: uuid.UUID, keys: list[str], provider: str | None) -> dict:
    """Compare 2–5 publications of a research session, using only their abstracts."""
    if not 2 <= len(keys) <= 5:
        raise ValidationFailedError("Select between 2 and 5 publications to compare.")
    session = get_session(db, session_id)
    pubs = {Publication.model_validate(r).key(): Publication.model_validate(r) for r in session.results}
    selected = [pubs[k] for k in keys if k in pubs]
    if len(selected) < 2:
        raise ValidationFailedError("Selected publications were not found in this research session.")
    without_abstract = [p.title for p in selected if not p.abstract]
    selected = [p for p in selected if p.abstract]
    if len(selected) < 2:
        raise ValidationFailedError("At least two selected publications need an abstract to be compared.")

    provider_name = resolve_provider(provider)
    labels = {f"P{i + 1}": p for i, p in enumerate(selected)}
    blocks = [evidence_block(ref, p.title, f"Year: {p.year or 'n/a'} | Type: {p.evidence_type} | Journal: {p.journal or 'n/a'}",
                             p.abstract[:1800]) for ref, p in labels.items()]
    prompt = "Publications:\n" + "\n\n".join(blocks) + f"\n\nCompare them. Use only the ids {', '.join(labels)}."
    result = invoke_structured(_ComparisonLLM, COMPARISON_SYSTEM, prompt, provider_name)

    valid = set(labels)
    aspects = [{"aspect": a.aspect, "values": [v.model_dump() for v in a.values if v.ref.strip().upper() in valid]}
               for a in result.aspects if a.aspect.strip()]
    comparison = {
        "publications": [{"ref": ref, "key": p.key(), "title": p.title, "year": p.year, "url": p.url,
                          "evidence_type": p.evidence_type, "journal": p.journal} for ref, p in labels.items()],
        "aspects": aspects,
        "agreements": result.agreements,
        "disagreements": result.disagreements,
        "summary": result.summary,
        "excluded_without_abstract": without_abstract,
        "provider": provider_name,
        "method": "LLM comparison of abstracts only (full texts not analysed).",
    }
    session.comparison = comparison
    return comparison
