"""Health, settings and dashboard endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.llm.prompts import PROMPT_VERSION
from app.llm.provider import check_ollama
from app.models.entities import Conversation, Report, ResearchSession, WorkflowRun
from app.rag import vector_store
from app.services import document_service

router = APIRouter(tags=["system"])


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    try:
        db.execute(text("SELECT 1"))
        database = {"reachable": True}
    except Exception as exc:  # noqa: BLE001
        database = {"reachable": False, "error": str(exc)}
    s = get_settings()
    return {
        "status": "ok" if database["reachable"] else "degraded",
        "database": database,
        "qdrant": vector_store.health(),
        "ollama": check_ollama(),
        "external_llm": {"configured": s.openai_enabled, "model": s.openai_model if s.openai_enabled else None,
                         "base_url": s.openai_base_url if s.openai_enabled else None},
    }


@router.get("/settings")
def settings_view() -> dict:
    """Non-secret configuration, shown on the Settings page."""
    s = get_settings()
    return {
        "default_provider": s.llm_provider,
        "providers": {
            "ollama": {"available": True, "model": s.ollama_model, "base_url": s.ollama_base_url, "num_ctx": s.ollama_num_ctx},
            "openai": {"available": s.openai_enabled, "model": s.openai_model, "base_url": s.openai_base_url},
        },
        "embedding_model": s.embedding_model,
        "sparse_model": s.sparse_model,
        "reranker_model": s.reranker_model,
        "workflow": {
            "rag_top_k": s.rag_top_k, "evidence_max_items": s.evidence_max_items,
            "min_relevant_evidence": s.min_relevant_evidence, "max_query_refinements": s.max_query_refinements,
            "max_answer_revisions": s.max_answer_revisions, "outdated_after_years": s.outdated_after_years,
        },
        "uploads": {"max_upload_mb": s.max_upload_mb, "allowed": [".pdf", ".txt", ".md"], "ocr_enabled": s.ocr_enabled},
        "prompt_version": PROMPT_VERSION,
        "external_sources": ["PubMed (NCBI E-utilities)", "Europe PMC REST API"],
    }


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)) -> dict:
    """Real counts and recent activity (no simulated statistics)."""
    runs_by_status = dict(db.execute(select(WorkflowRun.status, func.count()).group_by(WorkflowRun.status)).all())
    avg_ms = db.scalar(select(func.avg(WorkflowRun.duration_ms)).where(WorkflowRun.status == "completed"))
    recent_conversations = db.execute(
        select(Conversation.id, Conversation.title, Conversation.updated_at).order_by(Conversation.updated_at.desc()).limit(5)
    ).all()
    recent_runs = db.scalars(select(WorkflowRun).order_by(WorkflowRun.created_at.desc()).limit(6)).all()
    recent_research = db.scalars(select(ResearchSession).order_by(ResearchSession.created_at.desc()).limit(5)).all()
    return {
        "knowledge_base": document_service.kb_stats(db),
        "conversations": db.scalar(select(func.count()).select_from(Conversation)) or 0,
        "reports": db.scalar(select(func.count()).select_from(Report)) or 0,
        "research_sessions": db.scalar(select(func.count()).select_from(ResearchSession)) or 0,
        "runs": {"by_status": runs_by_status, "total": sum(runs_by_status.values()),
                 "avg_duration_ms": int(avg_ms) if avg_ms else None},
        "recent_conversations": [{"id": str(i), "title": t, "updated_at": u} for i, t, u in recent_conversations],
        "recent_runs": [{"id": str(r.id), "conversation_id": str(r.conversation_id), "question": r.question,
                         "status": r.status, "route": r.route, "duration_ms": r.duration_ms,
                         "provider": r.llm_provider, "created_at": r.created_at} for r in recent_runs],
        "recent_research": [{"id": str(s.id), "query": s.query, "result_count": s.result_count,
                             "created_at": s.created_at} for s in recent_research],
    }
