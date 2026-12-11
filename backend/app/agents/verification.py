"""Agent 4 — Verification Agent.

Two phases:

1. `assess_evidence` (before synthesis, deterministic): relevance from the
   cross-encoder score, sufficiency, evidence-type distribution, outdated
   sources, verification level (abstract vs full text).
2. `verify_claims` (after synthesis):
   a. deterministic citation check — every cited id must exist in the
      evidence set (catches fabricated citations with certainty);
   b. LLM entailment check of each claim against the passages it cites.
   If the LLM check fails, claims are marked `not_verified`: verification
   results are never fabricated.
"""

from __future__ import annotations

import logging
from collections import Counter

from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.exceptions import LLMError
from app.llm.prompts import VERIFICATION_SYSTEM, evidence_block
from app.llm.provider import invoke_structured
from app.schemas.domain import (
    ClaimVerification,
    DraftAnswer,
    Evidence,
    EvidenceAssessment,
    VerificationReport,
)

logger = logging.getLogger(__name__)

STRONG_TYPES = {"guideline", "systematic_review", "meta_analysis"}
# Relevance threshold on the sigmoid of the cross-encoder logit.
DEFAULT_RELEVANCE_THRESHOLD = 0.02


def relevance_threshold() -> float:
    configured = get_settings().min_relevance_score
    return configured if configured > 0 else DEFAULT_RELEVANCE_THRESHOLD


# --------------------------------------------------------------------------- #
# Phase 1 — evidence assessment
# --------------------------------------------------------------------------- #
def assess_evidence(evidence: list[Evidence]) -> tuple[list[Evidence], EvidenceAssessment]:
    threshold = relevance_threshold()
    settings = get_settings()
    assessed: list[Evidence] = []
    for ev in evidence:
        relevant = (ev.rerank_score if ev.rerank_score is not None else 1.0) >= threshold and bool(ev.passage.strip())
        assessed.append(ev.model_copy(update={"relevant": relevant}))

    relevant = [e for e in assessed if e.relevant]
    types = Counter(e.evidence_type for e in relevant)
    notes: list[str] = []
    if not evidence:
        notes.append("No evidence was retrieved from the knowledge base or external sources.")
    elif not relevant:
        notes.append("Retrieved passages were judged not relevant to the question by the reranker.")
    if relevant and not any(t in STRONG_TYPES for t in types):
        notes.append("No guideline, systematic review or meta-analysis among the relevant evidence.")
    if relevant and all(e.verification_level != "full_text_passage" for e in relevant):
        notes.append("Only abstracts were available; full texts were not checked.")
    outdated = [e.ref for e in relevant if e.is_outdated]
    if outdated:
        notes.append(f"{len(outdated)} relevant source(s) are older than {settings.outdated_after_years} years.")
    if any(e.evidence_type == "preprint" for e in relevant):
        notes.append("Some evidence comes from preprints that have not been peer reviewed.")

    assessment = EvidenceAssessment(
        relevant_count=len(relevant),
        total_count=len(assessed),
        sufficient=len(relevant) >= settings.min_relevant_evidence,
        outdated_refs=outdated,
        evidence_type_counts=dict(types),
        notes=notes,
    )
    return assessed, assessment


# --------------------------------------------------------------------------- #
# Phase 2 — claim verification
# --------------------------------------------------------------------------- #
class _ClaimVerdictLLM(BaseModel):
    claim_index: int
    verdict: str
    explanation: str = ""


class _VerificationLLM(BaseModel):
    claims: list[_ClaimVerdictLLM] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)


_VALID = {"supported", "partially_supported", "unsupported"}


def check_citations(draft: DraftAnswer, evidence_by_ref: dict[str, Evidence]) -> dict[int, ClaimVerification]:
    """Deterministic: claims citing nothing, or ids that do not exist, are citation errors."""
    errors: dict[int, ClaimVerification] = {}
    for i, claim in enumerate(draft.claims):
        refs = [r.strip().upper() for r in claim.evidence_refs]
        unknown = [r for r in refs if r not in evidence_by_ref]
        if not refs:
            errors[i] = ClaimVerification(claim_index=i, verdict="citation_error", explanation="Claim cites no evidence.")
        elif unknown and len(unknown) == len(refs):
            errors[i] = ClaimVerification(
                claim_index=i, verdict="citation_error", explanation=f"Cited ids do not exist: {', '.join(unknown)}"
            )
    return errors


def _build_prompt(draft: DraftAnswer, evidence_by_ref: dict[str, Evidence], indices: list[int]) -> str:
    used_refs: list[str] = []
    claim_lines = []
    for i in indices:
        claim = draft.claims[i]
        refs = [r.strip().upper() for r in claim.evidence_refs if r.strip().upper() in evidence_by_ref]
        used_refs.extend(refs)
        claim_lines.append(f"Claim {i}: {claim.text} [cites: {', '.join(refs)}]")
    blocks = [
        evidence_block(ref, evidence_by_ref[ref].title, f"Year: {evidence_by_ref[ref].year or 'n/a'}",
                       evidence_by_ref[ref].passage[:1200])
        for ref in dict.fromkeys(used_refs)
    ]
    return "Evidence:\n" + "\n\n".join(blocks) + "\n\nClaims to verify:\n" + "\n".join(claim_lines)


def verify_claims(draft: DraftAnswer, evidence: list[Evidence], provider: str) -> VerificationReport:
    evidence_by_ref = {e.ref.upper(): e for e in evidence}
    results: dict[int, ClaimVerification] = check_citations(draft, evidence_by_ref)
    to_check = [i for i in range(len(draft.claims)) if i not in results]
    contradictions: list[str] = []
    method = "Deterministic citation-id check"

    if to_check:
        try:
            llm_out = invoke_structured(
                _VerificationLLM, VERIFICATION_SYSTEM, _build_prompt(draft, evidence_by_ref, to_check), provider
            )
            method += " + LLM entailment check of each claim against its cited passages"
            by_index = {c.claim_index: c for c in llm_out.claims}
            for i in to_check:
                item = by_index.get(i)
                verdict = (item.verdict.strip().lower() if item else "")
                if verdict in _VALID:
                    results[i] = ClaimVerification(claim_index=i, verdict=verdict, explanation=item.explanation[:400])
                else:
                    results[i] = ClaimVerification(
                        claim_index=i, verdict="not_verified", explanation="Verifier returned no usable verdict."
                    )
            contradictions = [c for c in llm_out.contradictions if c.strip()][:5]
        except LLMError as exc:
            logger.warning("Claim verification LLM failed: %s", exc)
            method += " (LLM entailment check FAILED — claims marked not_verified)"
            for i in to_check:
                results[i] = ClaimVerification(claim_index=i, verdict="not_verified", explanation="Verification step failed.")

    ordered = [results[i] for i in sorted(results)]
    counts = Counter(r.verdict for r in ordered)
    return VerificationReport(
        claims=ordered,
        contradictions=contradictions,
        supported=counts.get("supported", 0),
        partially_supported=counts.get("partially_supported", 0),
        unsupported=counts.get("unsupported", 0),
        citation_errors=counts.get("citation_error", 0),
        not_verified=counts.get("not_verified", 0),
        method=method,
    )


def revision_feedback(draft: DraftAnswer, report: VerificationReport) -> str:
    lines = []
    for item in report.claims:
        if item.verdict in ("unsupported", "citation_error", "partially_supported"):
            lines.append(f'- Claim "{draft.claims[item.claim_index].text}" → {item.verdict}: {item.explanation}')
    return "\n".join(lines)


def needs_revision(report: VerificationReport) -> bool:
    return (report.unsupported + report.citation_errors) > 0
