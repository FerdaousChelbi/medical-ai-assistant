"""Test fixtures.

Tests run fully offline and deterministically:
* SQLite (in-memory) instead of PostgreSQL — same ORM models;
* in-memory Qdrant (qdrant-client local mode) — same collection/query code;
* real fastembed models (small, cached on disk after the first run);
* a scripted FakeLLM instead of Ollama/OpenAI;
* PubMed / Europe PMC calls replaced by fixtures.

All medical text used in tests is SYNTHETIC and marked as such.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

_tmp = Path(tempfile.mkdtemp(prefix="medai-tests-"))
os.environ.update(
    DATABASE_URL="sqlite+pysqlite:///:memory:",
    DOCUMENTS_DIR=str(_tmp / "documents"),
    REPORTS_DIR=str(_tmp / "reports"),
    INGESTION_WORKER_ENABLED="false",
    QDRANT_COLLECTION="test_kb",
    OPENAI_API_KEY="",
    LLM_PROVIDER="ollama",
    MIN_RELEVANT_EVIDENCE="2",
    MAX_QUERY_REFINEMENTS="1",
    MAX_ANSWER_REVISIONS="1",
)
# Keep the real model cache (avoids re-downloading embedding models)
os.environ.setdefault("MODEL_CACHE_DIR", str(BACKEND.parent / "data" / "models"))

from qdrant_client import QdrantClient  # noqa: E402

from app.core.exceptions import LLMError  # noqa: E402
from app.database import session as db_session  # noqa: E402
from app.rag import vector_store  # noqa: E402
from app.research.publication import Publication  # noqa: E402

SYNTHETIC_DOC = """SYNTHETIC TEST DOCUMENT - NOT MEDICAL GUIDANCE

ABSTRACT

This synthetic document describes the fictional condition Testitis for software testing purposes only.

DIAGNOSIS

In this synthetic test document, Testitis is diagnosed when the fictional Zeta marker exceeds 42 units on two separate occasions.
Ambulatory monitoring of the Zeta marker over 24 hours is described as the most reliable measurement method in this test text.

TREATMENT

The fictional drug Placebomab is described in this synthetic text as the first-line therapy for Testitis in adults.
Lifestyle measures such as regular exercise are described as an adjunct to Placebomab in this synthetic document.

REFERENCES

1. Fictional reference that must be dropped by the cleaning step.
"""


class FakeLLM:
    """Scripted stand-in for the language model, dispatching on the requested schema."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.analysis_overrides: dict = {}
        self.synthesis_claims: list[dict] | None = None
        self.verdicts: list[str] | None = None
        self.fail_on: set[str] = set()

    def __call__(self, schema, system_prompt: str, user_prompt: str, provider: str, **_):
        name = schema.__name__
        self.calls.append(name)
        if name in self.fail_on:
            raise LLMError(f"simulated failure for {name}")
        if name == "_AnalysisLLM":
            question = user_prompt.split("Current question:\n", 1)[-1].split("\n")[0]
            data = {
                "intent": "general_info", "safety": "safe", "language": "en", "main_topic": "testitis",
                "concepts": ["Testitis"], "keywords": ["testitis", "zeta marker"], "english_query": question,
                "query_variants": ["Testitis diagnosis Zeta marker"], "information_type": "diagnosis_criteria",
                "needs_clarification": False, "clarification_question": "", "needs_external_research": True,
            }
            data.update(self.analysis_overrides)
            return schema.model_validate(data)
        if name == "_SynthesisLLM":
            claims = self.synthesis_claims or [
                {"text": "Testitis is diagnosed when the Zeta marker exceeds 42 units twice.", "evidence_refs": ["E1"], "certainty": "probable"},
                {"text": "Placebomab is described as first-line therapy.", "evidence_refs": ["E1", "E2"], "certainty": "probable"},
            ]
            return schema.model_validate({"summary": "Synthetic summary.", "claims": claims, "contradictions": [], "evidence_gaps": []})
        if name == "_VerificationLLM":
            indices = [int(line.split(":")[0].replace("Claim", "").strip()) for line in user_prompt.splitlines() if line.startswith("Claim ")]
            verdicts = self.verdicts or ["supported"] * len(indices)
            return schema.model_validate({
                "claims": [{"claim_index": i, "verdict": verdicts[k % len(verdicts)], "explanation": "test"} for k, i in enumerate(indices)],
                "contradictions": [],
            })
        if name == "_ComparisonLLM":
            return schema.model_validate({
                "aspects": [{"aspect": "Design", "values": [{"ref": "P1", "finding": "RCT"}, {"ref": "P2", "finding": "Review"}]}],
                "agreements": ["Both discuss the topic"], "disagreements": [], "summary": "Synthetic comparison."})
        raise AssertionError(f"Unexpected schema {name}")


FAKE_PUBLICATIONS = [
    Publication(source="pubmed", title="Synthetic trial of Placebomab in Testitis", abstract="SYNTHETIC ABSTRACT: Placebomab reduced the Zeta marker in a fictional randomized trial of Testitis.",
                authors=["Doe J"], journal="Journal of Synthetic Tests", year=2024, pmid="99000001",
                url="https://pubmed.ncbi.nlm.nih.gov/99000001/", publication_types=["Randomized Controlled Trial"], evidence_type="rct"),
    Publication(source="europepmc", title="Synthetic review of Testitis", abstract="SYNTHETIC ABSTRACT: This fictional review summarises Testitis diagnosis using the Zeta marker.",
                authors=["Roe A"], journal="Synthetic Reviews", year=2010, pmid="99000002",
                url="https://europepmc.org/article/MED/99000002", publication_types=["Review"], evidence_type="review"),
]


@pytest.fixture(autouse=True)
def _isolated_stores():
    """Fresh SQLite DB and in-memory Qdrant for every test."""
    db_session.init_engine(os.environ["DATABASE_URL"])
    db_session.create_all()
    vector_store.set_client(QdrantClient(location=":memory:"))
    yield
    vector_store.set_client(None)
    db_session.Base.metadata.drop_all(db_session.get_engine())


@pytest.fixture
def fake_llm(monkeypatch) -> FakeLLM:
    fake = FakeLLM()
    import app.agents.analysis as a
    import app.agents.synthesis as s
    import app.agents.verification as v
    import app.services.research_service as r

    for module in (a, s, v, r):
        monkeypatch.setattr(module, "invoke_structured", fake)
    return fake


@pytest.fixture
def fake_research(monkeypatch):
    """Replace PubMed/Europe PMC with synthetic publications. Returns a controller dict."""
    state = {"fail": False, "calls": 0}

    def fake_search(query, year_from=None, max_results=None):
        state["calls"] += 1
        if state["fail"]:
            return [], {"pubmed": 0, "europepmc": 0}, {"pubmed": "timeout", "europepmc": "timeout"}
        return list(FAKE_PUBLICATIONS), {"pubmed": 1, "europepmc": 1}, {}

    import app.agents.research_agent as ra
    import app.services.research_service as rs

    monkeypatch.setattr(ra, "search_publications", fake_search)
    monkeypatch.setattr(rs, "search_publications", fake_search)
    return state


@pytest.fixture
def indexed_doc():
    """Index the synthetic document into the in-memory Qdrant through the real pipeline."""
    from app.database.session import session_scope
    from app.services import document_service, worker

    with session_scope() as db:
        doc = document_service.create_document(db, filename="testitis.txt", data=SYNTHETIC_DOC.encode(),
                                               title="Synthetic Testitis guideline", doc_type="guideline", year=2025)
        doc_id = doc.id
    assert worker.run_once()
    return doc_id


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c
