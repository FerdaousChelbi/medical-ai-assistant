"""LangGraph workflow: nodes, supervisor decisions and conditional routing.

                 ┌──────────┐
     START ─────▶│ analysis │ (Agent 1)
                 └────┬─────┘
                      ▼
                 ┌────────────┐  safety ──▶ safety_response ──▶ END
                 │ supervisor │  clarify ─▶ clarification ────▶ END
                 └────┬───────┘
          retrieve    │ (parallel fan-out, chosen per question)
             ┌────────┴─────────┐
             ▼                  ▼
        rag_agent (A2)    research_agent (A3)
             └────────┬─────────┘
                      ▼
               merge_evidence  (dedupe + cross-encoder rerank + E-ids)
                      ▼
            evidence_assessment (A4, phase 1) ──insufficient──▶ finalize
               │            └──refine (max N)──▶ query_refinement ─▶ (A2/A3 again)
               ▼
           synthesis (A5) ◀───────── revise (max N) ──┐
               ▼                                       │
        claim_verification (A4, phase 2) ─────────────┘
               ▼
           finalize ──▶ END

The supervisor's choices are explicit, deterministic functions of the typed
state (LLM outputs are inputs to those choices, never free-form plans), which
makes routing predictable, testable and bounded.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from app.agents import analysis as analysis_agent
from app.agents import rag_agent, research_agent, safety, synthesis, verification
from app.core.config import get_settings
from app.graph.state import GraphState
from app.graph.tracing import RunTracer
from app.rag.retriever import rerank_evidence
from app.schemas.domain import (
    AnalysisResult,
    DraftAnswer,
    EvidenceAssessment,
    FinalAnswer,
    Intent,
    SafetyCategory,
    VerificationReport,
)

logger = logging.getLogger(__name__)

NodeFn = Callable[[GraphState, RunTracer | None], tuple[dict[str, Any], dict[str, Any]]]


def _tracer(config: RunnableConfig | None) -> RunTracer | None:
    return ((config or {}).get("configurable") or {}).get("tracer")


def traced(name: str, fn: NodeFn, retries: int = 0) -> Callable[[GraphState, RunnableConfig], dict[str, Any]]:
    """Wrap a node: trace start/end, retry transient failures, convert errors to state."""

    def wrapper(state: GraphState, config: RunnableConfig) -> dict[str, Any]:
        tracer = _tracer(config)
        for attempt in range(1, retries + 2):
            if tracer:
                tracer.started(name, attempt)
            try:
                update, summary = fn(state, tracer)
                if tracer:
                    tracer.finished(name, "completed", summary)
                return update
            except Exception as exc:  # noqa: BLE001 - every failure is recorded and routed
                logger.exception("Node %s failed (attempt %s)", name, attempt)
                last_attempt = attempt == retries + 1
                if tracer:
                    tracer.finished(name, "failed", {"attempt": attempt, "will_retry": not last_attempt}, str(exc)[:500])
                if last_attempt:
                    return {"errors": [f"{name}: {exc}"[:500]], "failed_nodes": [name]}
                time.sleep(1.0 * attempt)
        return {}

    return wrapper


# --------------------------------------------------------------------------- #
# Nodes
# --------------------------------------------------------------------------- #
def analysis_node(state: GraphState, tracer: RunTracer | None):
    options = state.get("options") or {}
    result, warnings = analysis_agent.analyze(
        state["question"], state.get("history") or [], state["provider"],
        document_scope=bool(options.get("document_ids")),
    )
    summary = {
        "intent": result.intent.value, "safety": result.safety.value, "language": result.language,
        "main_topic": result.main_topic, "concepts": result.concepts, "keywords": result.keywords,
        "english_query": result.english_query, "needs_clarification": result.needs_clarification,
    }
    return {"analysis": result, "warnings": warnings, "refinements": 0, "revisions": 0, "broaden": False}, summary


def supervisor_node(state: GraphState, tracer: RunTracer | None):
    analysis: AnalysisResult = state["analysis"]
    options = state.get("options") or {}
    if analysis.safety != SafetyCategory.SAFE:
        route, plan, reason = "safety", [], f"Safety triage: {analysis.safety.value}"
    elif analysis.needs_clarification:
        route, plan, reason = "clarify", [], "Question too ambiguous to search"
    else:
        route = "retrieve"
        plan = ["rag_agent"]
        use_external = options.get("use_external", True)
        if analysis.intent == Intent.DOCUMENT_QUESTION or options.get("document_ids"):
            reason = "Question restricted to the knowledge base documents"
        elif not use_external:
            reason = "External research disabled by the user"
        else:
            plan.append("research_agent")
            reason = "Knowledge base + external literature (parallel)"
    if tracer:
        tracer.decision(route, reason, plan=plan)
    return {"route": route, "plan": plan}, {"route": route, "agents_selected": plan, "reason": reason}


def route_after_supervisor(state: GraphState) -> list[str] | str:
    if "supervisor" in (state.get("failed_nodes") or []):
        return "finalize"
    route = state.get("route")
    if route == "safety":
        return "safety_response"
    if route == "clarify":
        return "clarification"
    return state.get("plan") or ["rag_agent"]


def safety_response_node(state: GraphState, tracer: RunTracer | None):
    analysis: AnalysisResult = state["analysis"]
    message = safety.message_for(analysis.safety, analysis.language, suggestion="")
    final = FinalAnswer(status="safety_redirect", summary=message, markdown=message, confidence="none",
                        warnings=state.get("warnings") or [])
    return {"final": final}, {"category": analysis.safety.value, "retrieval_skipped": True}


def clarification_node(state: GraphState, tracer: RunTracer | None):
    analysis: AnalysisResult = state["analysis"]
    text = analysis.clarification_question or "Could you specify the condition, population or intervention you are interested in?"
    final = FinalAnswer(status="clarification_needed", summary=text, markdown=text, confidence="none")
    return {"final": final}, {"clarification_question": text}


def rag_node(state: GraphState, tracer: RunTracer | None):
    out = rag_agent.run(state["question"], state["analysis"], state.get("options") or {}, broaden=state.get("broaden", False))
    return {"raw_evidence": out.evidence}, out.summary()


def research_node(state: GraphState, tracer: RunTracer | None):
    out = research_agent.run(state["analysis"], state.get("options") or {}, broaden=state.get("broaden", False))
    update: dict[str, Any] = {"raw_evidence": out.evidence}
    if out.errors:
        update["warnings"] = [f"External source unavailable: {name}" for name in out.errors]
        if len(out.errors) == 2:
            raise RuntimeError("All external research sources failed: " + "; ".join(out.errors.values()))
    return update, out.summary()


def _source_key(ev) -> str:
    return f"doc:{ev.document_id}" if ev.document_id else ev.dedupe_key()


def diversify(ranked: list, max_items: int, per_source: int) -> list:
    """Pick evidence in rank order with at most `per_source` chunks per document.

    Without this, one long knowledge-base document can fill every slot and crowd
    out other relevant sources. Relevant items are capped first; remaining slots
    are then filled in rank order (so a single relevant document can still be used
    in depth when nothing else is relevant).
    """
    from app.agents.verification import relevance_threshold

    threshold = relevance_threshold()
    counts: dict[str, int] = {}
    chosen: list = []
    for ev in ranked:
        if len(chosen) >= max_items:
            break
        if ev.rerank_score is not None and ev.rerank_score < threshold:
            continue
        key = _source_key(ev)
        if counts.get(key, 0) < per_source:
            counts[key] = counts.get(key, 0) + 1
            chosen.append(ev)
    for ev in ranked:
        if len(chosen) >= max_items:
            break
        if not any(ev is c for c in chosen):
            chosen.append(ev)
    # keep overall rank order
    order = {id(ev): i for i, ev in enumerate(ranked)}
    return sorted(chosen, key=lambda e: order[id(e)])


def merge_node(state: GraphState, tracer: RunTracer | None):
    settings = get_settings()
    seen: dict[str, Any] = {}
    for ev in state.get("raw_evidence") or []:
        key = ev.dedupe_key()
        if key not in seen or (ev.passage and len(ev.passage) > len(seen[key].passage)):
            seen[key] = ev
    unique = list(seen.values())
    warnings: list[str] = []
    try:
        ranked = rerank_evidence(state["analysis"].english_query or state["question"], unique)
    except Exception as exc:  # noqa: BLE001 - fall back to retrieval order
        logger.warning("Reranker failed: %s", exc)
        warnings.append("Reranking unavailable; retrieval order was used.")
        ranked = sorted(unique, key=lambda e: e.retrieval_score or 0, reverse=True)
    chosen = diversify(ranked, settings.evidence_max_items, settings.evidence_max_per_source)
    selected = [e.model_copy(update={"ref": f"E{i + 1}"}) for i, e in enumerate(chosen)]
    summary = {
        "candidates": len(state.get("raw_evidence") or []),
        "unique": len(unique),
        "selected": len(selected),
        "by_source": {s: sum(1 for e in selected if e.source_type == s) for s in ("kb", "pubmed", "europepmc")},
        "top": [{"ref": e.ref, "title": e.title[:90], "score": e.rerank_score} for e in selected[:5]],
    }
    return {"evidence": selected, "warnings": warnings}, summary


def assessment_node(state: GraphState, tracer: RunTracer | None):
    settings = get_settings()
    evidence, assessment = verification.assess_evidence(state.get("evidence") or [])
    refinements = state.get("refinements", 0)
    if assessment.sufficient:
        next_step, reason = "synthesis", f"{assessment.relevant_count} relevant evidence items"
    elif refinements < settings.max_query_refinements:
        next_step, reason = "refine", f"Only {assessment.relevant_count} relevant items: broadening search"
    elif assessment.relevant_count > 0:
        next_step, reason = "synthesis", "Limited evidence after refinement: answering with low confidence"
    else:
        next_step, reason = "insufficient", "No relevant evidence after refinement"
    if tracer:
        tracer.decision(next_step, reason)
    summary = {**assessment.model_dump(), "next_step": next_step, "reason": reason}
    return {"evidence": evidence, "assessment": assessment, "next_step": next_step}, summary


def route_after_assessment(state: GraphState) -> str:
    return {"refine": "query_refinement", "synthesis": "synthesis"}.get(state.get("next_step", ""), "finalize")


def refinement_node(state: GraphState, tracer: RunTracer | None):
    plan = list(state.get("plan") or ["rag_agent"])
    options = state.get("options") or {}
    if "research_agent" not in plan and options.get("use_external", True) and not options.get("document_ids"):
        plan.append("research_agent")
    summary = {"refinement": state.get("refinements", 0) + 1, "broadened": True, "agents": plan,
               "changes": "keyword query added, year/type filters removed"}
    return {"plan": plan, "broaden": True, "refinements": state.get("refinements", 0) + 1}, summary


def route_after_refinement(state: GraphState) -> list[str]:
    return state.get("plan") or ["rag_agent"]


def synthesis_node(state: GraphState, tracer: RunTracer | None):
    draft = synthesis.synthesize(
        state["question"], state["analysis"], state.get("evidence") or [], state["provider"],
        feedback=state.get("revision_feedback", ""),
    )
    summary = {"claims": len(draft.claims), "contradictions": len(draft.contradictions),
               "evidence_gaps": len(draft.evidence_gaps), "revision": state.get("revisions", 0)}
    return {"draft": draft}, summary


def route_after_synthesis(state: GraphState) -> str:
    return "finalize" if "synthesis" in (state.get("failed_nodes") or []) or not state.get("draft") else "claim_verification"


def claim_verification_node(state: GraphState, tracer: RunTracer | None):
    settings = get_settings()
    draft: DraftAnswer = state["draft"]
    report = verification.verify_claims(draft, state.get("evidence") or [], state["provider"])
    revisions = state.get("revisions", 0)
    update: dict[str, Any] = {"verification": report}
    if verification.needs_revision(report) and revisions < settings.max_answer_revisions:
        next_step, reason = "revise", f"{report.unsupported + report.citation_errors} claim(s) not supported: revising"
        update.update(revisions=revisions + 1, revision_feedback=verification.revision_feedback(draft, report))
    else:
        next_step, reason = "finalize", "Verification complete"
    update["next_step"] = next_step
    if tracer:
        tracer.decision(next_step, reason)
    summary = {k: v for k, v in report.model_dump().items() if k != "claims"}
    summary["verdicts"] = [c.verdict for c in report.claims]
    summary["next_step"] = next_step
    return update, summary


def route_after_verification(state: GraphState) -> str:
    return "synthesis" if state.get("next_step") == "revise" else "finalize"


def finalize_node(state: GraphState, tracer: RunTracer | None):
    analysis: AnalysisResult | None = state.get("analysis")
    warnings = list(dict.fromkeys(state.get("warnings") or []))
    assessment = state.get("assessment") or EvidenceAssessment()
    failed = state.get("failed_nodes") or []
    if analysis is None or "synthesis" in failed or ("supervisor" in failed):
        errs = "; ".join(state.get("errors") or ["unknown error"])
        msg = ("The workflow could not complete because a required step failed. "
               "Please check that the language model is running and retry.")
        final = FinalAnswer(status="error", summary=msg, markdown=f"{msg}\n\n`{errs[:300]}`", warnings=warnings)
    elif not state.get("draft"):
        final = synthesis.insufficient_evidence_answer(analysis, assessment, warnings)
    else:
        final = synthesis.finalize(analysis, state.get("evidence") or [], assessment, state["draft"],
                                   state.get("verification") or VerificationReport(), warnings)
    summary = {"status": final.status, "claims": len(final.claims), "removed_claims": len(final.removed_claims),
               "references": len(final.references), "confidence": final.confidence}
    return {"final": final}, summary


# --------------------------------------------------------------------------- #
# Graph assembly
# --------------------------------------------------------------------------- #
def build_graph():
    g = StateGraph(GraphState)
    g.add_node("analysis", traced("analysis", analysis_node))
    g.add_node("supervisor", traced("supervisor", supervisor_node))
    g.add_node("safety_response", traced("safety_response", safety_response_node))
    g.add_node("clarification", traced("clarification", clarification_node))
    g.add_node("rag_agent", traced("rag_agent", rag_node, retries=1))
    g.add_node("research_agent", traced("research_agent", research_node, retries=1))
    g.add_node("merge_evidence", traced("merge_evidence", merge_node))
    g.add_node("evidence_assessment", traced("evidence_assessment", assessment_node))
    g.add_node("query_refinement", traced("query_refinement", refinement_node))
    g.add_node("synthesis", traced("synthesis", synthesis_node))
    g.add_node("claim_verification", traced("claim_verification", claim_verification_node))
    g.add_node("finalize", traced("finalize", finalize_node))

    g.add_edge(START, "analysis")
    g.add_edge("analysis", "supervisor")
    g.add_conditional_edges("supervisor", route_after_supervisor,
                            ["safety_response", "clarification", "rag_agent", "research_agent", "finalize"])
    g.add_edge("safety_response", END)
    g.add_edge("clarification", END)
    g.add_edge("rag_agent", "merge_evidence")
    g.add_edge("research_agent", "merge_evidence")
    g.add_edge("merge_evidence", "evidence_assessment")
    g.add_conditional_edges("evidence_assessment", route_after_assessment,
                            ["query_refinement", "synthesis", "finalize"])
    g.add_conditional_edges("query_refinement", route_after_refinement, ["rag_agent", "research_agent"])
    g.add_conditional_edges("synthesis", route_after_synthesis, ["claim_verification", "finalize"])
    g.add_conditional_edges("claim_verification", route_after_verification, ["synthesis", "finalize"])
    g.add_edge("finalize", END)
    return g.compile()


_graph = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


def run_workflow(question: str, *, run_id: str, provider: str, history: list[dict] | None = None,
                 options: dict | None = None, tracer: RunTracer | None = None) -> GraphState:
    initial: GraphState = {
        "run_id": run_id, "question": question, "history": history or [], "options": options or {},
        "provider": provider, "raw_evidence": [], "warnings": [], "errors": [], "failed_nodes": [],
    }
    return get_graph().invoke(initial, config={"configurable": {"tracer": tracer}, "recursion_limit": 40})
