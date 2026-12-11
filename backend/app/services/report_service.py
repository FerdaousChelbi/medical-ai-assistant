"""Structured report generation (Markdown) and PDF export (PyMuPDF Story).

Reports are built deterministically from the stored, already-verified answer
and its evidence — no new LLM call — so the report contains exactly what was
verified, with the same references.
"""

from __future__ import annotations

import html
import uuid
from datetime import datetime, timezone
from pathlib import Path

import markdown as md
import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.synthesis import EVIDENCE_LABELS
from app.core.config import get_settings
from app.core.exceptions import NotFoundError, ValidationFailedError
from app.models.entities import EvidenceItem, Message, Report, WorkflowRun

REPORT_CSS = """
body { font-family: sans-serif; font-size: 10pt; color: #1e293b; line-height: 1.4; }
h1 { font-size: 17pt; color: #0c4a6e; margin-bottom: 4pt; }
h2 { font-size: 13pt; color: #0369a1; margin-top: 14pt; border-bottom: 1px solid #bae6fd; }
h3 { font-size: 11pt; color: #0f766e; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid #cbd5e1; padding: 3pt; font-size: 8.5pt; vertical-align: top; }
th { background-color: #e0f2fe; }
blockquote { color: #475569; font-style: italic; }
.meta { color: #64748b; font-size: 8.5pt; }
"""


def _table(headers: list[str], rows: list[list[str]]) -> str:
    def esc(v: str) -> str:
        return str(v).replace("|", "\\|").replace("\n", " ")
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def build_markdown(question: str, structured: dict, evidence: list[EvidenceItem], run: WorkflowRun) -> str:
    created = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    refs = structured.get("references") or []
    claims = structured.get("claims") or []
    verification = structured.get("verification") or {}
    out = [
        "# Medical Evidence Report",
        f"<p class='meta'>Generated {created} · Model: {run.llm_provider}/{run.llm_model} · "
        f"Confidence: {structured.get('confidence', 'n/a')} · Status: {structured.get('status')}</p>",
        "## 1. Research question", question,
        "## 2. Summary", structured.get("summary") or "_No summary._",
        "## 3. Main findings",
    ]
    if claims:
        for c in claims:
            cites = "".join(f"[{n}]" for n in c.get("citations", []))
            out.append(f"- {c['text']} {cites} — *{c.get('certainty')}, {c.get('verdict', '').replace('_', ' ')}*")
    else:
        out.append("_No verified findings: the available evidence was insufficient._")
    out.append("## 4. Retrieved evidence")
    if evidence:
        # Reference numbers are per source: chunks of the same document share one number.
        num_by_ref = {r.get("ref"): r.get("number") for r in refs}
        num_by_source = {(r.get("source_type"), r.get("title")): r.get("number") for r in refs}
        rows = []
        for e in sorted(evidence, key=lambda x: int(x.ref[1:]) if x.ref[1:].isdigit() else 0):
            source = "Knowledge base" if e.source_type == "kb" else ("PubMed" if e.source_type == "pubmed" else "Europe PMC")
            number = num_by_ref.get(e.ref) or num_by_source.get((e.source_type, e.title))
            rows.append([e.ref, e.title[:110], source, str(e.year or "n/a"),
                         EVIDENCE_LABELS.get(e.evidence_type, e.evidence_type),
                         f"{e.score:.2f}" if e.score is not None else "n/a",
                         "yes" if (e.data or {}).get("relevant", True) else "no",
                         f"[{number}]" if number else "—"])
        out.append(_table(["Id", "Title", "Source", "Year", "Type", "Relevance", "Relevant", "Cited"], rows))
        out.append("_Relevance: cross-encoder reranker score (0–1). Cited: reference number in the answer; "
                   "relevant evidence may be left uncited when it adds nothing to the verified claims._")
    else:
        out.append("_No evidence retrieved._")
    out.append("## 5. Comparisons and conflicting evidence")
    contradictions = structured.get("contradictions") or []
    out += [f"- {c}" for c in contradictions] if contradictions else ["_No contradictions were detected between the sources used._"]
    out.append("## 6. Verification")
    if verification:
        out.append(f"Method: {verification.get('method', 'n/a')}.")
        out.append(f"Supported: {verification.get('supported', 0)} · Partially supported: "
                   f"{verification.get('partially_supported', 0)} · Unsupported: {verification.get('unsupported', 0)} · "
                   f"Citation errors: {verification.get('citation_errors', 0)} · Not verified: {verification.get('not_verified', 0)}")
    removed = structured.get("removed_claims") or []
    if removed:
        out.append("Claims removed because the sources did not support them:")
        out += [f"- {c}" for c in removed]
    out.append("## 7. Limitations and evidence gaps")
    for item in (structured.get("evidence_gaps") or []) + (structured.get("limitations") or []):
        out.append(f"- {item}")
    out.append("## 8. References")
    if refs:
        for r in refs:
            parts = [f"[{r['number']}]", f"{r['authors']}." if r.get("authors") else "", f"{r['title']}.",
                     f"{r['journal']}." if r.get("journal") else "", f"{r['year']}." if r.get("year") else "",
                     f"PMID {r['pmid']}." if r.get("pmid") else "", f"doi:{r['doi']}." if r.get("doi") else "",
                     r.get("url") or ""]
            out.append(" ".join(p for p in parts if p) + "  ")
    else:
        out.append("_No references._")
    out.append("")
    out.append(f"> {structured.get('disclaimer') or 'Not medical advice.'}")
    return "\n\n".join(out)


def render_pdf(markdown_text: str, title: str, path: Path) -> None:
    body = md.markdown(markdown_text, extensions=["tables", "sane_lists"])
    document = f"<html><head><title>{html.escape(title)}</title></head><body>{body}</body></html>"
    story = pymupdf.Story(html=document, user_css=REPORT_CSS)
    writer = pymupdf.DocumentWriter(str(path))
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (48, 48, -48, -48)
    more = True
    while more:
        device = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()


def create_report(db: Session, message_id: uuid.UUID) -> Report:
    message = db.get(Message, message_id)
    if message is None or message.role != "assistant":
        raise NotFoundError("Assistant message not found.")
    structured = message.structured or {}
    if structured.get("status") not in ("answered", "insufficient_evidence"):
        raise ValidationFailedError("Reports can only be generated from research answers.")
    run = db.get(WorkflowRun, message.run_id) if message.run_id else None
    if run is None:
        raise NotFoundError("Workflow run for this message not found.")
    evidence = list(db.scalars(select(EvidenceItem).where(EvidenceItem.run_id == run.id)))
    markdown_text = build_markdown(run.question, structured, evidence, run)
    title = run.question if len(run.question) <= 120 else run.question[:117] + "..."

    report = Report(title=title, conversation_id=message.conversation_id, message_id=message.id, markdown=markdown_text)
    db.add(report)
    db.flush()
    reports_dir = get_settings().reports_dir
    reports_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = reports_dir / f"report-{report.id}.pdf"
    render_pdf(markdown_text, title, pdf_path)
    report.pdf_path = str(pdf_path)
    return report


def list_reports(db: Session) -> list[Report]:
    return list(db.scalars(select(Report).order_by(Report.created_at.desc())))


def get_report(db: Session, report_id: uuid.UUID) -> Report:
    r = db.get(Report, report_id)
    if r is None:
        raise NotFoundError("Report not found.")
    return r


def delete_report(db: Session, report_id: uuid.UUID) -> None:
    r = get_report(db, report_id)
    if r.pdf_path:
        Path(r.pdf_path).unlink(missing_ok=True)
    db.delete(r)
