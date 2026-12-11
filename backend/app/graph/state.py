"""Shared LangGraph state.

List fields with `operator.add` reducers are written concurrently by parallel
nodes (RAG + Research agents) and merged by LangGraph.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from app.schemas.domain import (
    AnalysisResult,
    DraftAnswer,
    Evidence,
    EvidenceAssessment,
    FinalAnswer,
    VerificationReport,
)


class GraphState(TypedDict, total=False):
    # Inputs
    run_id: str
    question: str
    history: list[dict[str, Any]]
    options: dict[str, Any]
    provider: str

    # Agent outputs
    analysis: AnalysisResult
    plan: list[str]  # retrieval agents selected by the supervisor
    route: str  # safety | clarify | retrieve
    raw_evidence: Annotated[list[Evidence], operator.add]
    evidence: list[Evidence]
    assessment: EvidenceAssessment
    draft: DraftAnswer
    verification: VerificationReport
    final: FinalAnswer

    # Control
    next_step: str
    broaden: bool
    refinements: int
    revisions: int
    revision_feedback: str

    # Diagnostics
    warnings: Annotated[list[str], operator.add]
    errors: Annotated[list[str], operator.add]
    failed_nodes: Annotated[list[str], operator.add]
