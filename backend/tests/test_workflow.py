"""LangGraph orchestration tests: routing, parallel agents, loops, failure recovery.

Each test checks *which nodes ran* (agent selection / routing evaluation) as
well as the final answer.
"""

from __future__ import annotations

from app.graph.tracing import RunTracer
from app.graph.workflow import run_workflow


def run(question: str, **options):
    tracer = RunTracer("00000000-0000-0000-0000-000000000001", persist=False)
    state = run_workflow(question, run_id=tracer.run_id, provider="ollama", options=options, tracer=tracer)
    nodes = [s["node"] for s in tracer.steps]
    return state, nodes, tracer


def test_full_route_runs_rag_and_research_in_parallel(fake_llm, fake_research, indexed_doc):
    state, nodes, tracer = run("How is Testitis diagnosed with the Zeta marker?")
    assert {"rag_agent", "research_agent"} <= set(nodes)
    assert nodes.index("merge_evidence") > max(nodes.index("rag_agent"), nodes.index("research_agent"))
    assert nodes[-1] == "finalize"
    final = state["final"]
    assert final.status == "answered"
    assert final.references and all(r.title for r in final.references)
    assert {e.source_type for e in state["evidence"]} >= {"kb"}
    assert fake_llm.calls == ["_AnalysisLLM", "_SynthesisLLM", "_VerificationLLM"]
    assert all(s["status"] == "completed" for s in tracer.steps)


def test_emergency_short_circuits_without_retrieval(fake_llm, fake_research, indexed_doc):
    state, nodes, _ = run("I have chest pain right now and can't breathe, what do I do?")
    assert nodes == ["analysis", "supervisor", "safety_response"]
    assert state["final"].status == "safety_redirect"
    assert fake_research["calls"] == 0


def test_personal_advice_is_redirected(fake_llm, fake_research):
    state, nodes, _ = run("What dose of Placebomab should I give my 4 year old son?")
    assert "rag_agent" not in nodes and state["final"].status == "safety_redirect"
    assert "qualified clinician" in state["final"].markdown


def test_clarification_route(fake_llm, fake_research):
    fake_llm.analysis_overrides = {"needs_clarification": True, "clarification_question": "Which condition do you mean?"}
    state, nodes, _ = run("Is it dangerous?")
    assert nodes[-1] == "clarification" and state["final"].status == "clarification_needed"


def test_document_scope_skips_external_research(fake_llm, fake_research, indexed_doc):
    state, nodes, _ = run("What is the first-line therapy for Testitis?", document_ids=[str(indexed_doc)])
    assert "research_agent" not in nodes and fake_research["calls"] == 0
    assert all(e.source_type == "kb" for e in state["evidence"])


def test_external_failure_degrades_gracefully(fake_llm, fake_research, indexed_doc):
    fake_research["fail"] = True
    state, nodes, tracer = run("How is Testitis diagnosed with the Zeta marker?")
    failed = [s for s in tracer.steps if s["status"] == "failed"]
    assert failed and all(s["node"] == "research_agent" for s in failed)
    assert state["final"].status == "answered"  # answered from the knowledge base
    assert any("research_agent" in e for e in state["errors"])


def test_no_evidence_triggers_one_refinement_then_insufficient(fake_llm, fake_research):
    fake_research["fail"] = True  # empty KB + no external results
    state, nodes, _ = run("What is the treatment of a disease nobody has studied?")
    assert nodes.count("query_refinement") == 1
    assert nodes.count("evidence_assessment") == 2
    assert "synthesis" not in nodes
    assert state["final"].status == "insufficient_evidence"


def test_unsupported_claims_trigger_bounded_revision(fake_llm, fake_research, indexed_doc):
    fake_llm.verdicts = ["unsupported"]
    state, nodes, _ = run("How is Testitis diagnosed with the Zeta marker?")
    assert nodes.count("synthesis") == 2 and nodes.count("claim_verification") == 2  # MAX_ANSWER_REVISIONS=1
    final = state["final"]
    assert not final.claims and final.removed_claims and final.status == "insufficient_evidence"


def test_fabricated_citation_is_removed(fake_llm, fake_research, indexed_doc):
    fake_llm.synthesis_claims = [
        {"text": "Grounded claim.", "evidence_refs": ["E1"], "certainty": "probable"},
        {"text": "Claim citing a non-existent source.", "evidence_refs": ["E99"], "certainty": "established"},
    ]
    state, _, _ = run("How is Testitis diagnosed with the Zeta marker?")
    final = state["final"]
    assert [c.text for c in final.claims] == ["Grounded claim."]
    assert "Claim citing a non-existent source." in final.removed_claims


def test_synthesis_failure_produces_error_answer(fake_llm, fake_research, indexed_doc):
    fake_llm.fail_on = {"_SynthesisLLM"}
    state, nodes, _ = run("How is Testitis diagnosed with the Zeta marker?")
    assert nodes[-1] == "finalize" and "claim_verification" not in nodes
    assert state["final"].status == "error"


def test_execution_is_consistent_across_runs(fake_llm, fake_research, indexed_doc):
    first, nodes1, _ = run("How is Testitis diagnosed with the Zeta marker?")
    second, nodes2, _ = run("How is Testitis diagnosed with the Zeta marker?")
    assert sorted(nodes1) == sorted(nodes2)
    assert [e.title for e in first["evidence"]] == [e.title for e in second["evidence"]]


def test_diversify_caps_chunks_per_document_but_fills_when_nothing_else_is_relevant():
    from app.graph.workflow import diversify
    from app.schemas.domain import Evidence

    kb = [Evidence(ref="", source_type="kb", title="Long review", passage=f"p{i}", document_id="d1", rerank_score=0.99) for i in range(6)]
    ext = [Evidence(ref="", source_type="pubmed", title=f"Paper {i}", passage="a", pmid=str(i), rerank_score=0.9) for i in range(3)]
    noise = [Evidence(ref="", source_type="pubmed", title="Off topic", passage="a", pmid="99", rerank_score=0.001)]
    picked = diversify(kb + ext + noise, max_items=6, per_source=3)
    assert sum(e.document_id == "d1" for e in picked) == 3 and sum(e.source_type == "pubmed" for e in picked) == 3
    # only one relevant document: it may fill the slots, irrelevant items come last
    picked = diversify(kb + noise, max_items=6, per_source=3)
    assert [e.document_id for e in picked] == ["d1"] * 6
