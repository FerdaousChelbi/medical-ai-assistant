"""Unit tests: extraction, cleaning, chunking, indexing, retrieval."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from app.rag import vector_store
from app.rag.chunking import chunk_pages, is_heading
from app.rag.cleaning import clean_pages, clean_text
from app.rag.extraction import PageText, extract
from app.rag.retriever import rerank_evidence, search_kb
from app.rag.vector_store import SearchFilters


def test_clean_text_repairs_hyphenation_and_whitespace():
    assert clean_text("hyper-\ntension   is   common") == "hypertension is common"


def test_clean_pages_removes_repeated_headers_page_numbers_and_references():
    def body(i: int) -> str:
        # body sentences that differ only by a number must NOT be mistaken for headers
        return "\n".join(f"Content of page {i} line {k} about blood pressure in cohort {k}." for k in range(8))

    pages = [PageText(number=i, text=f"Journal of Tests 2025 · Vol {i}\n{body(i)}\nPage {i} of 4") for i in range(1, 5)]
    pages[3] = PageText(number=4, text=f"Journal of Tests 2025 · Vol 4\n{body(4)}\nReferences\n1. Some citation")
    cleaned = clean_pages(pages)
    joined = "\n".join(p.text for p in cleaned)
    assert "Journal of Tests" not in joined
    assert "Some citation" not in joined
    assert "Content of page 1" in joined
    assert not any(line.strip().isdigit() for line in joined.splitlines())


def test_heading_detection():
    assert is_heading("METHODS")
    assert is_heading("2.1 Study population")
    assert is_heading("Results")
    assert not is_heading("This is a normal sentence that continues for a while and ends.")


def test_chunking_tracks_sections_pages_and_size():
    text_p1 = "INTRODUCTION\n\n" + "\n\n".join(f"Intro paragraph {i} " + "word " * 60 for i in range(4))
    text_p2 = "RESULTS\n\n" + "\n\n".join(f"Result paragraph {i} " + "word " * 60 for i in range(4))
    chunks = chunk_pages([PageText(1, text_p1), PageText(2, text_p2)], target_chars=800, max_chars=1200)
    assert len(chunks) >= 3
    assert all(len(c.text) <= 1700 for c in chunks)
    assert {c.section for c in chunks} == {"INTRODUCTION", "RESULTS"}
    results = [c for c in chunks if c.section == "RESULTS"]
    assert all(c.page_start == 2 for c in results)
    assert len({c.chunk_id("doc") for c in chunks}) == len(chunks)  # stable unique ids


def test_pdf_extraction(tmp_path: Path):
    pdf = tmp_path / "synthetic.pdf"
    doc = pymupdf.open()
    for i in range(2):
        page = doc.new_page()
        page.insert_text((72, 72), f"Synthetic page {i + 1}: the Zeta marker is a fictional test analyte.")
    doc.save(pdf)
    extracted = extract(pdf, "application/pdf")
    assert extracted.page_count == 2
    assert "Zeta marker" in extracted.pages[1].text
    assert extracted.ocr_pages == 0


def test_indexing_and_hybrid_retrieval(indexed_doc):
    assert vector_store.count_document_vectors(str(indexed_doc)) >= 2
    hits = search_kb(["How is Testitis diagnosed with the Zeta marker?"])
    assert hits and "Zeta marker" in hits[0].passage
    assert hits[0].source_type == "kb" and hits[0].document_id == str(indexed_doc)
    assert hits[0].verification_level == "full_text_passage"
    # bibliography removed during cleaning
    assert not any("Fictional reference" in h.passage for h in hits)


def test_metadata_filter_excludes_other_documents(indexed_doc):
    hits = search_kb(["Zeta marker"], SearchFilters(document_ids=["00000000-0000-0000-0000-000000000000"]))
    assert hits == []


def test_reranker_separates_relevant_from_irrelevant(indexed_doc):
    relevant = rerank_evidence("Which drug is first-line therapy for Testitis?", search_kb(["Placebomab first-line therapy"]))
    assert relevant[0].rerank_score > 0.5
    off_topic = rerank_evidence("What is the treatment of influenza with oseltamivir?", search_kb(["influenza oseltamivir"]))
    assert all((e.rerank_score or 0) < 0.05 for e in off_topic)
