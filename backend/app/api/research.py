"""Scientific research endpoints (PubMed + Europe PMC)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.api import CompareRequest, ResearchSearchRequest, ResearchSessionOut, ResearchSessionSummary
from app.services import research_service

router = APIRouter(prefix="/research", tags=["research"])


@router.post("/search", response_model=ResearchSessionOut)
def search(body: ResearchSearchRequest, db: Session = Depends(get_db)):
    return research_service.search(db, body.query, body.max_results, body.year_from)


@router.get("/sessions", response_model=list[ResearchSessionSummary])
def sessions(db: Session = Depends(get_db)):
    return research_service.list_sessions(db)


@router.get("/sessions/{session_id}", response_model=ResearchSessionOut)
def get_session(session_id: uuid.UUID, db: Session = Depends(get_db)):
    return research_service.get_session(db, session_id)


@router.post("/sessions/{session_id}/compare")
def compare(session_id: uuid.UUID, body: CompareRequest, db: Session = Depends(get_db)) -> dict:
    """LLM comparison of 2–5 selected publications (abstracts only)."""
    return research_service.compare(db, session_id, body.keys, body.provider)
