"""Chat use cases: start a workflow run, persist results, conversation history."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationFailedError
from app.database.session import session_scope
from app.graph.tracing import RunTracer, event_bus
from app.graph.workflow import run_workflow
from app.llm.provider import model_name_for, resolve_provider
from app.models.entities import Conversation, EvidenceItem, Message, WorkflowRun
from app.schemas.domain import FinalAnswer

logger = logging.getLogger(__name__)

# CPU-only machines cannot run several local-LLM workflows at once: runs queue up.
_run_slots = threading.Semaphore(1)
MAX_QUESTION_CHARS = 2000


def _title_from(question: str) -> str:
    q = " ".join(question.split())
    return q if len(q) <= 80 else q[:77].rstrip() + "..."


def start_run(db: Session, *, question: str, conversation_id: uuid.UUID | None, provider: str | None,
              options: dict[str, Any]) -> tuple[Conversation, WorkflowRun, Message]:
    question = question.strip()
    if not question:
        raise ValidationFailedError("Question must not be empty.")
    if len(question) > MAX_QUESTION_CHARS:
        raise ValidationFailedError(f"Question is too long (max {MAX_QUESTION_CHARS} characters).")
    provider_name = resolve_provider(provider)

    if conversation_id:
        conversation = db.get(Conversation, conversation_id)
        if conversation is None:
            raise NotFoundError("Conversation not found.")
    else:
        conversation = Conversation(title=_title_from(question))
        db.add(conversation)
        db.flush()

    user_msg = Message(conversation_id=conversation.id, role="user", content=question)
    db.add(user_msg)
    run = WorkflowRun(conversation_id=conversation.id, question=question, status="queued",
                      llm_provider=provider_name, llm_model=model_name_for(provider_name), options=options)
    db.add(run)
    conversation.updated_at = datetime.now(timezone.utc)
    db.flush()
    user_msg.run_id = run.id
    return conversation, run, user_msg


def _history(conversation_id: uuid.UUID, exclude_run: uuid.UUID) -> list[dict[str, str]]:
    with session_scope() as db:
        msgs = db.scalars(select(Message).where(Message.conversation_id == conversation_id)
                          .order_by(Message.created_at)).all()
        history = [{"role": m.role, "content": m.content if m.role == "user" else (m.structured or {}).get("summary", m.content)}
                   for m in msgs if m.run_id != exclude_run]
    return history[-6:]


def execute_run(run_id: uuid.UUID) -> None:
    """Execute a queued run (called in a background thread)."""
    rid = str(run_id)
    event_bus.open(rid)
    tracer = RunTracer(rid)
    with session_scope() as db:
        run = db.get(WorkflowRun, run_id)
        if run is None:
            return
        question, provider, options, conv_id = run.question, run.llm_provider, dict(run.options or {}), run.conversation_id

    event_bus.publish(rid, {"type": "run_queued"})
    with _run_slots:
        started = time.perf_counter()
        with session_scope() as db:
            db.get(WorkflowRun, run_id).status = "running"
        event_bus.publish(rid, {"type": "run_started", "provider": provider})
        try:
            state = run_workflow(question, run_id=rid, provider=provider, history=_history(conv_id, run_id),
                                 options=options, tracer=tracer)
            final: FinalAnswer = state.get("final") or FinalAnswer(status="error", summary="No answer produced.",
                                                                   markdown="No answer produced.")
            duration = int((time.perf_counter() - started) * 1000)
            message_id = _persist_result(run_id, state, final, duration)
            event_bus.publish(rid, {"type": "run_completed", "status": final.status, "message_id": str(message_id),
                                    "duration_ms": duration})
        except Exception as exc:  # noqa: BLE001
            logger.exception("Run %s failed", rid)
            duration = int((time.perf_counter() - started) * 1000)
            message_id = _persist_failure(run_id, str(exc), duration)
            event_bus.publish(rid, {"type": "run_failed", "error": str(exc)[:500], "message_id": str(message_id)})
        finally:
            event_bus.close(rid)


def _persist_result(run_id: uuid.UUID, state: dict, final: FinalAnswer, duration: int) -> uuid.UUID:
    analysis = state.get("analysis")
    with session_scope() as db:
        run = db.get(WorkflowRun, run_id)
        run.status = "failed" if final.status == "error" else "completed"
        run.route = state.get("route")
        run.duration_ms = duration
        run.finished_at = datetime.now(timezone.utc)
        run.error = "; ".join(state.get("errors") or []) or None
        for ev in state.get("evidence") or []:
            db.add(EvidenceItem(
                run_id=run_id, ref=ev.ref, source_type=ev.source_type,
                document_id=uuid.UUID(ev.document_id) if ev.document_id else None, chunk_id=ev.chunk_id,
                pmid=ev.pmid, doi=ev.doi, url=ev.url, title=ev.title[:2000], year=ev.year,
                evidence_type=ev.evidence_type, passage=ev.passage, score=ev.rerank_score,
                verification_level=ev.verification_level,
                data={"relevant": ev.relevant, "journal": ev.journal, "authors": ev.authors[:10],
                      "page_start": ev.page_start, "page_end": ev.page_end, "section": ev.section,
                      "is_outdated": ev.is_outdated, "publication_types": ev.publication_types},
            ))
        structured = final.model_dump()
        structured["analysis"] = analysis.model_dump(mode="json") if analysis else None
        structured["verification"] = state["verification"].model_dump() if state.get("verification") else None
        structured["assessment"] = state["assessment"].model_dump() if state.get("assessment") else None
        msg = Message(conversation_id=run.conversation_id, role="assistant", content=final.markdown,
                      structured=structured, run_id=run_id)
        db.add(msg)
        db.flush()
        return msg.id


def _persist_failure(run_id: uuid.UUID, error: str, duration: int) -> uuid.UUID:
    text = "The workflow failed unexpectedly. Please retry; if the problem persists check the backend logs."
    with session_scope() as db:
        run = db.get(WorkflowRun, run_id)
        run.status, run.error, run.duration_ms = "failed", error[:2000], duration
        run.finished_at = datetime.now(timezone.utc)
        msg = Message(conversation_id=run.conversation_id, role="assistant", content=text,
                      structured={"status": "error", "summary": text}, run_id=run_id)
        db.add(msg)
        db.flush()
        return msg.id


def recover_interrupted_runs() -> int:
    """Runs left queued/running by a previous process can never finish: mark them failed (with a message)."""
    note = "Interrupted: the server restarted while this workflow was running. Please ask the question again."
    with session_scope() as db:
        runs = db.scalars(select(WorkflowRun).where(WorkflowRun.status.in_(("queued", "running")))).all()
        for run in runs:
            run.status, run.error = "failed", note
            run.finished_at = datetime.now(timezone.utc)
            db.add(Message(conversation_id=run.conversation_id, role="assistant", content=note,
                           structured={"status": "error", "summary": note, "markdown": note}, run_id=run.id))
        return len(runs)


def launch_in_background(run_id: uuid.UUID) -> None:
    threading.Thread(target=execute_run, args=(run_id,), name=f"run-{run_id}", daemon=True).start()


# --------------------------------------------------------------------------- #
# Queries
# --------------------------------------------------------------------------- #
def list_conversations(db: Session, limit: int = 100) -> list[dict]:
    counts = (select(Message.conversation_id, func.count().label("n")).group_by(Message.conversation_id).subquery())
    rows = db.execute(
        select(Conversation, counts.c.n).outerjoin(counts, counts.c.conversation_id == Conversation.id)
        .order_by(Conversation.updated_at.desc()).limit(limit)
    ).all()
    return [{"id": c.id, "title": c.title, "created_at": c.created_at, "updated_at": c.updated_at,
             "message_count": n or 0} for c, n in rows]


def get_conversation(db: Session, conversation_id: uuid.UUID) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise NotFoundError("Conversation not found.")
    return conv


def delete_conversation(db: Session, conversation_id: uuid.UUID) -> None:
    db.delete(get_conversation(db, conversation_id))


def rename_conversation(db: Session, conversation_id: uuid.UUID, title: str) -> Conversation:
    conv = get_conversation(db, conversation_id)
    title = title.strip()
    if not title:
        raise ValidationFailedError("Title must not be empty.")
    conv.title = title[:300]
    return conv


def get_run(db: Session, run_id: uuid.UUID) -> WorkflowRun:
    run = db.get(WorkflowRun, run_id)
    if run is None:
        raise NotFoundError("Run not found.")
    return run
