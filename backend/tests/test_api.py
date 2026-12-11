"""API + database integration tests (FastAPI TestClient, SQLite, in-memory Qdrant)."""

from __future__ import annotations

import time

import pymupdf

from app.rag import vector_store
from app.services import chat_service, worker
from tests.conftest import SYNTHETIC_DOC


def _pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=10)
    return doc.tobytes()


def test_health(client):
    body = client.get("/api/health").json()
    assert body["database"]["reachable"] and body["qdrant"]["reachable"]


def test_upload_validation(client):
    assert client.post("/api/documents", files={"file": ("x.exe", b"MZ...", "application/octet-stream")}).status_code == 422
    r = client.post("/api/documents", files={"file": ("fake.pdf", b"not a pdf", "application/pdf")})
    assert r.status_code == 422 and "signature" in r.json()["detail"]
    assert client.post("/api/documents", files={"file": ("e.txt", b"", "text/plain")}).status_code == 422
    r = client.post("/api/documents", files={"file": ("a.txt", b"x", "text/plain")}, data={"doc_type": "bogus"})
    assert r.status_code == 422


def test_pdf_upload_index_search_and_delete_without_orphans(client):
    pdf = _pdf_bytes(SYNTHETIC_DOC.replace("\n\n", "\n"))
    r = client.post("/api/documents", files={"file": ("testitis.pdf", pdf, "application/pdf")},
                    data={"title": "Synthetic PDF", "doc_type": "guideline", "year": "2025"})
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["status"] == "queued"

    # duplicate content is rejected
    assert client.post("/api/documents", files={"file": ("copy.pdf", pdf, "application/pdf")}).status_code == 409

    assert worker.run_once()
    doc = client.get(f"/api/documents/{doc['id']}").json()
    assert doc["status"] == "indexed" and doc["chunk_count"] >= 1 and doc["page_count"] == 1
    assert vector_store.count_document_vectors(doc["id"]) == doc["chunk_count"]

    hits = client.post("/api/documents/search", json={"query": "Zeta marker diagnosis threshold"}).json()
    assert hits and hits[0]["document_id"] == doc["id"] and hits[0]["rerank_score"] > 0.5

    assert client.get("/api/documents/stats").json()["chunks"] == doc["chunk_count"]
    assert client.delete(f"/api/documents/{doc['id']}").status_code == 204
    assert vector_store.count_document_vectors(doc["id"]) == 0
    assert client.get(f"/api/documents/{doc['id']}").status_code == 404


def test_failed_ingestion_is_reported(client):
    r = client.post("/api/documents", files={"file": ("blank.pdf", pymupdf.open().tobytes() if False else _blank_pdf(), "application/pdf")})
    doc = r.json()
    worker.run_once()
    doc = client.get(f"/api/documents/{doc['id']}").json()
    assert doc["status"] == "failed" and "No extractable text" in doc["error"]


def _blank_pdf() -> bytes:
    d = pymupdf.open()
    d.new_page()
    return d.tobytes()


def _wait_run(client, run_id: str, timeout: float = 60) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] in ("completed", "failed"):
            return run
        time.sleep(0.2)
    raise AssertionError("run did not finish")


def test_chat_end_to_end_persists_history_and_generates_pdf_report(client, fake_llm, fake_research, indexed_doc):
    r = client.post("/api/chat", json={"question": "How is Testitis diagnosed with the Zeta marker?", "provider": "ollama"})
    assert r.status_code == 202, r.text
    start = r.json()
    run = _wait_run(client, start["run_id"])
    assert run["status"] == "completed" and run["route"] == "retrieve"
    assert {s["node"] for s in run["steps"]} >= {"analysis", "supervisor", "rag_agent", "research_agent", "synthesis", "claim_verification"}
    assert run["evidence"] and all(e["ref"].startswith("E") for e in run["evidence"])

    # SSE replay of a finished run
    with client.stream("GET", f"/api/runs/{start['run_id']}/events") as stream:
        body = "".join(stream.iter_text())
    assert "event: node_completed" in body and "run_completed" in body

    conv = client.get(f"/api/conversations/{start['conversation_id']}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"]
    answer = conv["messages"][1]
    assert answer["structured"]["status"] == "answered" and answer["structured"]["references"]

    # follow-up in the same conversation
    r2 = client.post("/api/chat", json={"question": "And what is the treatment?", "conversation_id": start["conversation_id"]})
    _wait_run(client, r2.json()["run_id"])
    assert len(client.get(f"/api/conversations/{start['conversation_id']}").json()["messages"]) == 4

    report = client.post("/api/reports", json={"message_id": answer["id"]})
    assert report.status_code == 201, report.text
    rep = report.json()
    for section in ("Research question", "Summary", "Retrieved evidence", "Main findings", "Comparisons", "Limitations", "References"):
        assert section in rep["markdown"]
    pdf = client.get(f"/api/reports/{rep['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    dash = client.get("/api/dashboard").json()
    assert dash["conversations"] == 1 and dash["reports"] == 1 and dash["runs"]["total"] == 2

    assert client.delete(f"/api/conversations/{start['conversation_id']}").status_code == 204
    assert client.get("/api/conversations").json() == []


def test_chat_validation(client):
    assert client.post("/api/chat", json={"question": ""}).status_code == 422
    r = client.post("/api/chat", json={"question": "x", "provider": "openai"})
    assert r.status_code == 422 and "OPENAI_API_KEY" in r.json()["detail"]
    assert client.post("/api/chat", json={"question": "x", "provider": "unknown"}).status_code == 422


def test_interrupted_runs_are_recovered(client, fake_llm):
    from app.database.session import session_scope

    with session_scope() as db:
        _, run, _ = chat_service.start_run(db, question="Q", conversation_id=None, provider="ollama", options={})
        run_id = run.id
    assert chat_service.recover_interrupted_runs() == 1
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "failed" and "Interrupted" in run["error"]


def test_research_search_and_compare(client, fake_llm, fake_research):
    session = client.post("/api/research/search", json={"query": "Testitis Placebomab"}).json()
    assert session["result_count"] == 2 and session["results"][0]["pmid"] == "99000001"
    keys = [f"pmid:{p['pmid']}" for p in session["results"]]
    comparison = client.post(f"/api/research/sessions/{session['id']}/compare", json={"keys": keys}).json()
    assert comparison["aspects"] and comparison["publications"][0]["ref"] == "P1"
    assert client.post(f"/api/research/sessions/{session['id']}/compare", json={"keys": keys[:1]}).status_code == 422
    assert len(client.get("/api/research/sessions").json()) == 1
