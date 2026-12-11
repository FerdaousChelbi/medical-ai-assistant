"""Retrieval evaluation against the LIVE knowledge base (Qdrant + reranker).

Document-level gold set: each question is answerable from one of the open-access
documents imported during development (titles matched by substring). Off-topic
questions must be rejected (max rerank score below the relevance threshold).

Metrics: hit@1, hit@5, MRR over in-scope questions; rejection rate on off-topic.

Run:  .venv\\Scripts\\python -m evaluation.rag_eval   (from backend/, stack running)
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from app.core.config import get_settings
from app.database.session import init_engine, session_scope
from app.models.entities import Document
from app.rag.retriever import rerank_evidence, search_kb

GOLD = [
    ("How should blood pressure be measured in children?", "Hypertension in Children"),
    ("What blood pressure percentile defines hypertension in adolescents?", "Hypertension in Children"),
    ("When should ambulatory blood pressure monitoring be used in paediatric patients?", "Hypertension in Children"),
    ("What are secondary causes of hypertension in children?", "Hypertension in Children"),
    ("What blood pressure target does the 2025 AHA/ACC guideline recommend for adults?", "2025 AHA/ACC"),
    ("What does the 2025 AHA/ACC hypertension guideline say about cardiovascular risk estimation with PREVENT?", "2025 AHA/ACC"),
    ("When should antihypertensive medication be started according to the 2025 AHA/ACC guideline?", "2025 AHA/ACC"),
    ("Is type 2 diabetes associated with an increased risk of dementia?", "cognitive impairment"),
    ("What mechanisms link insulin resistance to cognitive decline?", "cognitive impairment"),
    ("Does hypoglycaemia increase the risk of cognitive impairment in diabetes?", "cognitive impairment"),
    ("Which antidiabetic drugs may protect cognitive function?", "cognitive impairment"),
    ("What is the role of pharmacists and nurses in type 2 diabetes care in primary care?", "Primary Care"),
    ("How can multidisciplinary teams improve glycaemic control in primary care?", "Primary Care"),
    ("What barriers limit type 2 diabetes management in primary care?", "Primary Care"),
]
OFF_TOPIC = [
    "What is the treatment of influenza with oseltamivir?",
    "How is acute appendicitis diagnosed with ultrasound?",
    "What is the first-line therapy for rheumatoid arthritis?",
    "What are the side effects of isotretinoin for acne?",
    "How effective is the HPV vaccine against cervical cancer?",
]


def main() -> int:
    settings = get_settings()
    init_engine(settings.database_url)
    with session_scope() as db:
        titles = {str(d.id): d.title for d in db.query(Document).filter(Document.status == "indexed")}
    threshold = 0.02
    rows, rr, hit1, hit5 = [], [], 0, 0
    t0 = time.time()
    for question, expected in GOLD:
        evidence = rerank_evidence(question, search_kb([question], top_k=settings.rag_top_k))
        docs: list[str] = []
        for e in sorted(evidence, key=lambda x: -(x.rerank_score or 0)):
            if e.document_id and str(e.document_id) not in docs:
                docs.append(str(e.document_id))
        rank = next((i + 1 for i, d in enumerate(docs) if expected.lower() in titles.get(d, "").lower()), None)
        rr.append(1 / rank if rank else 0.0)
        hit1 += rank == 1
        hit5 += bool(rank and rank <= 5)
        top = max((e.rerank_score or 0 for e in evidence), default=0)
        rows.append({"question": question, "expected": expected, "rank": rank, "top_score": round(top, 4)})

    rejected = 0
    for question in OFF_TOPIC:
        evidence = rerank_evidence(question, search_kb([question], top_k=settings.rag_top_k))
        top = max((e.rerank_score or 0 for e in evidence), default=0)
        rejected += top < threshold
        rows.append({"question": question, "expected": None, "top_score": round(top, 4), "rejected": top < threshold})

    n = len(GOLD)
    summary = {
        "documents_indexed": len(titles),
        "in_scope_questions": n,
        "hit@1": round(hit1 / n, 3),
        "hit@5": round(hit5 / n, 3),
        "mrr": round(sum(rr) / n, 3),
        "off_topic_questions": len(OFF_TOPIC),
        "off_topic_rejection_rate": round(rejected / len(OFF_TOPIC), 3),
        "relevance_threshold": threshold,
        "seconds": round(time.time() - t0, 1),
    }
    out = Path(__file__).with_name("results")
    out.mkdir(exist_ok=True)
    (out / "rag_eval.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))
    print("SUMMARY", json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
