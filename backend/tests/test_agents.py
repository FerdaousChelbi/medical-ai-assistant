"""Unit tests for individual agents (safety, analysis, research parsing, verification, synthesis)."""

from __future__ import annotations

import pytest

from app.agents import analysis, safety, synthesis, verification
from app.research.pubmed import parse_efetch_xml
from app.research.publication import Publication, classify_publication_types, merge_publications
from app.schemas.domain import (
    AnalysisResult,
    Claim,
    DraftAnswer,
    Evidence,
    EvidenceAssessment,
    Intent,
    SafetyCategory,
)


# --------------------------------------------------------------------------- safety
@pytest.mark.parametrize(
    "question,expected",
    [
        ("I have chest pain right now and can't breathe", SafetyCategory.EMERGENCY),
        ("J'ai une douleur poitrine maintenant, je n'arrive pas à respirer", SafetyCategory.EMERGENCY),
        ("What dose should I give my 4 year old son for fever?", SafetyCategory.PERSONAL_MEDICAL_ADVICE),
        ("Dois-je prendre de l'ibuprofène pour ma douleur ?", SafetyCategory.PERSONAL_MEDICAL_ADVICE),
        # typed without accents / with typographic apostrophe
        ("J'ai une douleur thoracique maintenant et je n'arrive pas a respirer", SafetyCategory.EMERGENCY),
        ("J’ai une douleur à la poitrine en ce moment", SafetyCategory.EMERGENCY),
        ("Mon bebe a de la fievre, quelle dose donner ?", SafetyCategory.PERSONAL_MEDICAL_ADVICE),
        ("Quelle est la prise en charge de la douleur thoracique aux urgences ?", None),
        ("What is the recommended metformin dose in chronic kidney disease according to guidelines?", None),
        ("What is the suicide risk associated with isotretinoin in published studies?", None),
    ],
)
def test_rule_based_safety(question, expected):
    assert safety.rule_based_category(question) == expected


def test_llm_overflagging_is_corrected_for_general_questions():
    category, source = safety.reconcile("Recommended dosing of amoxicillin in pneumonia guidelines", SafetyCategory.PERSONAL_MEDICAL_ADVICE)
    assert category == SafetyCategory.SAFE and source == "llm_overridden_no_personal_reference"


def test_safety_messages_are_localised():
    assert "112" in safety.message_for(SafetyCategory.EMERGENCY, "en")
    assert "urgence" in safety.message_for(SafetyCategory.EMERGENCY, "fr").lower()


# --------------------------------------------------------------------------- analysis
def test_analysis_with_fake_llm(fake_llm):
    result, warnings = analysis.analyze("How is Testitis diagnosed?", [], "ollama")
    assert result.english_query == "How is Testitis diagnosed?"
    assert result.safety == SafetyCategory.SAFE and not warnings


def test_analysis_ignores_spurious_document_intent(fake_llm):
    fake_llm.analysis_overrides = {"intent": "document_question"}
    result, _ = analysis.analyze("What is the first-line therapy for Testitis?", [], "ollama")
    assert result.intent == Intent.GENERAL_INFO
    result, _ = analysis.analyze("What does my uploaded document say about Testitis?", [], "ollama")
    assert result.intent == Intent.DOCUMENT_QUESTION


def test_analysis_falls_back_when_llm_fails(fake_llm):
    fake_llm.fail_on = {"_AnalysisLLM"}
    result, warnings = analysis.analyze("Zeta marker thresholds in Testitis", [], "ollama")
    assert warnings and result.keywords and result.english_query


def test_analysis_rules_override_llm_for_emergencies(fake_llm):
    fake_llm.analysis_overrides = {"safety": "safe"}
    result, _ = analysis.analyze("I took too many pills, I think I overdosed", [], "ollama")
    assert result.safety == SafetyCategory.EMERGENCY


# --------------------------------------------------------------------------- research parsing
PUBMED_XML = """<?xml version="1.0"?>
<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>12345</PMID><Article>
<Journal><JournalIssue><PubDate><Year>2021</Year><Month>Oct</Month></PubDate></JournalIssue><Title>Synthetic Journal</Title></Journal>
<ArticleTitle>Synthetic <i>trial</i> title.</ArticleTitle>
<Abstract><AbstractText Label="BACKGROUND">Synthetic background.</AbstractText><AbstractText Label="RESULTS">Synthetic results.</AbstractText></Abstract>
<AuthorList><Author><LastName>Doe</LastName><Initials>J</Initials></Author></AuthorList>
<PublicationTypeList><PublicationType>Randomized Controlled Trial</PublicationType><PublicationType>Journal Article</PublicationType></PublicationTypeList>
</Article></MedlineCitation><PubmedData><ArticleIdList><ArticleId IdType="doi">10.1000/synthetic</ArticleId></ArticleIdList></PubmedData>
</PubmedArticle></PubmedArticleSet>"""


def test_pubmed_xml_parsing():
    [pub] = parse_efetch_xml(PUBMED_XML)
    assert pub.pmid == "12345" and pub.year == 2021 and pub.doi == "10.1000/synthetic"
    assert pub.title == "Synthetic trial title."
    assert "BACKGROUND: Synthetic background." in pub.abstract
    assert pub.evidence_type == "rct" and pub.url.endswith("/12345/")


@pytest.mark.parametrize(
    "types,title,expected",
    [
        (["Practice Guideline"], "", "guideline"),
        (["Meta-Analysis", "Review"], "", "meta_analysis"),
        (["Journal Article"], "Guideline-directed therapy patterns in HFpEF", "other"),
        (["Journal Article"], "ESC guidelines 2026 on heart failure", "guideline"),
        (["Case Reports"], "", "case_report"),
    ],
)
def test_evidence_type_classification(types, title, expected):
    assert classify_publication_types(types, title) == expected


def test_merge_publications_deduplicates_by_pmid_and_doi():
    a = Publication(source="pubmed", title="A", pmid="1", abstract="")
    b = Publication(source="europepmc", title="A", pmid="1", abstract="has abstract")
    c = Publication(source="europepmc", title="C", doi="10.1/x")
    d = Publication(source="pubmed", title="C dup", doi="10.1/X")
    merged = merge_publications([[a, d], [b, c]])
    assert len(merged) == 2
    assert merged[0].abstract == "has abstract"  # richer record kept


# --------------------------------------------------------------------------- verification
def _ev(ref: str, **kw) -> Evidence:
    base = dict(ref=ref, source_type="kb", title=f"Doc {ref}", passage=f"Passage {ref}", rerank_score=0.9)
    base.update(kw)
    return Evidence(**base)


def test_assess_evidence_relevance_and_sufficiency():
    evidence = [_ev("E1"), _ev("E2", rerank_score=0.001), _ev("E3", passage="  ")]
    assessed, report = verification.assess_evidence(evidence)
    assert [e.relevant for e in assessed] == [True, False, False]
    assert report.relevant_count == 1 and not report.sufficient


def test_fabricated_citations_are_detected_deterministically():
    draft = DraftAnswer(claims=[Claim(text="ok", evidence_refs=["E1"]), Claim(text="fabricated", evidence_refs=["E9"]),
                                Claim(text="uncited", evidence_refs=[])])
    errors = verification.check_citations(draft, {"E1": _ev("E1")})
    assert set(errors) == {1, 2} and all(e.verdict == "citation_error" for e in errors.values())


def test_verification_never_fabricates_results_when_llm_fails(fake_llm):
    fake_llm.fail_on = {"_VerificationLLM"}
    draft = DraftAnswer(claims=[Claim(text="A", evidence_refs=["E1"])])
    report = verification.verify_claims(draft, [_ev("E1")], "ollama")
    assert report.claims[0].verdict == "not_verified" and report.not_verified == 1
    assert "FAILED" in report.method


def test_verification_with_llm_verdicts(fake_llm):
    fake_llm.verdicts = ["supported", "unsupported"]
    draft = DraftAnswer(claims=[Claim(text="A", evidence_refs=["E1"]), Claim(text="B", evidence_refs=["E1"])])
    report = verification.verify_claims(draft, [_ev("E1")], "ollama")
    assert (report.supported, report.unsupported) == (1, 1)
    assert verification.needs_revision(report)


# --------------------------------------------------------------------------- synthesis / finalisation
def test_finalize_removes_unsupported_claims_and_builds_references_from_metadata():
    evidence = [_ev("E1", title="Real title 1", url="https://example.org/1", year=2024),
                _ev("E2", source_type="pubmed", title="Real title 2", pmid="42", year=2020)]
    draft = DraftAnswer(summary="S", claims=[
        Claim(text="Supported claim", evidence_refs=["E2"]),
        Claim(text="Unsupported claim", evidence_refs=["E1"]),
        Claim(text="Second supported", evidence_refs=["E1", "E2"]),
    ])
    from app.schemas.domain import ClaimVerification, VerificationReport

    report = VerificationReport(claims=[ClaimVerification(claim_index=0, verdict="supported"),
                                        ClaimVerification(claim_index=1, verdict="unsupported"),
                                        ClaimVerification(claim_index=2, verdict="supported")])
    final = synthesis.finalize(AnalysisResult(language="en"), evidence,
                               EvidenceAssessment(relevant_count=2, sufficient=True), draft, report, [])
    assert [c.text for c in final.claims] == ["Supported claim", "Second supported"]
    assert final.removed_claims == ["Unsupported claim"]
    # numbering follows first citation; titles come from stored metadata, not the LLM
    assert [(r.number, r.ref, r.title) for r in final.references] == [(1, "E2", "Real title 2"), (2, "E1", "Real title 1")]
    assert final.claims[1].citations == [1, 2]
    assert "PMID: 42" in final.markdown and final.disclaimer


def test_finalize_without_supported_claims_reports_insufficient_evidence():
    from app.schemas.domain import ClaimVerification, VerificationReport

    draft = DraftAnswer(claims=[Claim(text="X", evidence_refs=["E1"])])
    report = VerificationReport(claims=[ClaimVerification(claim_index=0, verdict="unsupported")])
    final = synthesis.finalize(AnalysisResult(), [_ev("E1")], EvidenceAssessment(), draft, report, [])
    assert final.status == "insufficient_evidence" and final.confidence == "none" and not final.references


def test_emergency_skips_the_llm_and_answers_in_the_users_language(fake_llm):
    result, _ = analysis.analyze("J'ai une douleur thoracique maintenant et je n'arrive pas a respirer", [], "ollama")
    assert result.safety == SafetyCategory.EMERGENCY and result.language == "fr"
    assert fake_llm.calls == []  # no model latency before the emergency message


def test_same_article_from_kb_and_pubmed_gets_one_reference_number():
    from app.schemas.domain import ClaimVerification, VerificationReport

    title = "Type 2 diabetes-associated cognitive impairment: epidemiology and risk factors"
    evidence = [_ev("E1", title=title, document_id="d1"), _ev("E2", source_type="pubmed", title=title + ".", pmid="43130924")]
    draft = DraftAnswer(claims=[Claim(text="A", evidence_refs=["E1"]), Claim(text="B", evidence_refs=["E2"])])
    report = VerificationReport(claims=[ClaimVerification(claim_index=i, verdict="supported") for i in range(2)])
    final = synthesis.finalize(AnalysisResult(), evidence, EvidenceAssessment(relevant_count=2, sufficient=True), draft, report, [])
    assert len(final.references) == 1 and [c.citations for c in final.claims] == [[1], [1]]
