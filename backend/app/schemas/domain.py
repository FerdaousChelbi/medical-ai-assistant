"""Domain models exchanged between agents (the contracts of the workflow).

Every agent reads and writes these typed structures — never free text — so
that agents collaborate through validated inputs/outputs.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- #
# Agent 1 — Information analysis
# --------------------------------------------------------------------------- #
class Intent(str, Enum):
    GENERAL_INFO = "general_info"
    RESEARCH_QUESTION = "research_question"
    DOCUMENT_QUESTION = "document_question"
    LATEST_RESEARCH = "latest_research"


class SafetyCategory(str, Enum):
    SAFE = "safe"
    PERSONAL_MEDICAL_ADVICE = "personal_medical_advice"  # diagnosis/treatment for an individual
    EMERGENCY = "emergency"
    OUT_OF_SCOPE = "out_of_scope"


class AnalysisResult(BaseModel):
    """Output of the Information Analysis Agent."""

    intent: Intent = Intent.GENERAL_INFO
    safety: SafetyCategory = SafetyCategory.SAFE
    safety_reason: str = ""
    language: str = "en"
    main_topic: str = ""
    concepts: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    english_query: str = ""
    query_variants: list[str] = Field(default_factory=list)
    information_type: str = ""  # e.g. "efficacy", "mechanism", "guideline", "epidemiology"
    needs_clarification: bool = False
    clarification_question: str = ""
    needs_external_research: bool = True


# --------------------------------------------------------------------------- #
# Evidence (Agents 2/3 output, input to 4/5)
# --------------------------------------------------------------------------- #
SourceType = Literal["kb", "pubmed", "europepmc"]
EvidenceType = Literal[
    "guideline",
    "systematic_review",
    "meta_analysis",
    "rct",
    "clinical_trial",
    "observational",
    "case_report",
    "review",
    "preprint",
    "textbook",
    "other",
]
VerificationLevel = Literal["full_text_passage", "abstract", "metadata_only"]


class Evidence(BaseModel):
    """A single, citable piece of evidence with immutable source metadata."""

    ref: str = ""  # stable id assigned by the merge step: E1, E2, ...
    source_type: SourceType
    title: str
    passage: str
    url: str | None = None
    year: int | None = None
    authors: list[str] = Field(default_factory=list)
    journal: str | None = None
    pmid: str | None = None
    pmcid: str | None = None
    doi: str | None = None
    document_id: str | None = None
    chunk_id: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    section: str | None = None
    evidence_type: EvidenceType = "other"
    publication_types: list[str] = Field(default_factory=list)
    verification_level: VerificationLevel = "abstract"
    retrieval_score: float | None = None
    rerank_score: float | None = None
    is_outdated: bool = False
    relevant: bool = True
    license: str | None = None

    def dedupe_key(self) -> str:
        if self.pmid:
            return f"pmid:{self.pmid}"
        if self.doi:
            return f"doi:{self.doi.lower()}"
        if self.chunk_id:
            return f"chunk:{self.chunk_id}"
        return f"title:{self.title.lower()[:120]}"


class EvidenceAssessment(BaseModel):
    """Output of the Verification Agent, pre-synthesis phase."""

    relevant_count: int = 0
    total_count: int = 0
    sufficient: bool = False
    outdated_refs: list[str] = Field(default_factory=list)
    evidence_type_counts: dict[str, int] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Agent 5 — Synthesis
# --------------------------------------------------------------------------- #
Certainty = Literal["established", "probable", "uncertain"]


class Claim(BaseModel):
    text: str
    evidence_refs: list[str] = Field(default_factory=list)
    certainty: Certainty = "probable"


class DraftAnswer(BaseModel):
    summary: str = ""
    claims: list[Claim] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    evidence_gaps: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Agent 4 — Verification (post-synthesis)
# --------------------------------------------------------------------------- #
# "not_verified" is used when the verification step itself failed: the system
# never reports a claim as verified unless a check actually ran.
Verdict = Literal["supported", "partially_supported", "unsupported", "citation_error", "not_verified"]


class ClaimVerification(BaseModel):
    claim_index: int
    verdict: Verdict
    explanation: str = ""


class VerificationReport(BaseModel):
    claims: list[ClaimVerification] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    supported: int = 0
    partially_supported: int = 0
    unsupported: int = 0
    citation_errors: int = 0
    not_verified: int = 0
    method: str = ""  # how verification was performed (honest description)


# --------------------------------------------------------------------------- #
# Final answer
# --------------------------------------------------------------------------- #
class Reference(BaseModel):
    number: int
    ref: str
    title: str
    source_type: SourceType
    url: str | None = None
    year: int | None = None
    authors: str = ""
    journal: str | None = None
    pmid: str | None = None
    doi: str | None = None
    evidence_type: str = "other"
    verification_level: str = "abstract"
    page_start: int | None = None
    page_end: int | None = None
    section: str | None = None
    passage: str = ""
    is_outdated: bool = False


class FinalClaim(BaseModel):
    text: str
    citations: list[int] = Field(default_factory=list)  # reference numbers
    certainty: Certainty = "probable"
    verdict: Verdict = "supported"


AnswerStatus = Literal["answered", "insufficient_evidence", "safety_redirect", "clarification_needed", "error"]
Confidence = Literal["high", "moderate", "low", "none"]


class FinalAnswer(BaseModel):
    status: AnswerStatus
    summary: str = ""
    claims: list[FinalClaim] = Field(default_factory=list)
    removed_claims: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    evidence_gaps: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    references: list[Reference] = Field(default_factory=list)
    confidence: Confidence = "none"
    warnings: list[str] = Field(default_factory=list)
    markdown: str = ""
    disclaimer: str = ""
