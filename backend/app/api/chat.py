"""Chat, conversations and workflow-run endpoints (incl. SSE event stream)."""

from __future__ import annotations

import asyncio
import json
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database.session import get_db, session_scope
from app.graph.tracing import event_bus
from app.models.entities import WorkflowRun
from app.schemas.api import (
    ChatRequest,
    ChatStartResponse,
    ConversationOut,
    ConversationSummary,
    MessageOut,
    RenameRequest,
    RunOut,
)
from app.services import chat_service

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatStartResponse, status_code=202)
def start_chat(body: ChatRequest, db: Session = Depends(get_db)) -> ChatStartResponse:
    """Start the multi-agent workflow for a question. Progress: GET /runs/{run_id}/events (SSE)."""
    conversation, run, user_msg = chat_service.start_run(
        db, question=body.question, conversation_id=body.conversation_id, provider=body.provider,
        options=body.options.model_dump(),
    )
    db.commit()
    chat_service.launch_in_background(run.id)
    return ChatStartResponse(conversation_id=conversation.id, run_id=run.id, user_message_id=user_msg.id,
                             provider=run.llm_provider, model=run.llm_model)


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: uuid.UUID, db: Session = Depends(get_db)) -> WorkflowRun:
    return chat_service.get_run(db, run_id)


def _sse(event: dict) -> str:
    return f"event: {event.get('type', 'message')}\ndata: {json.dumps(event, default=str)}\n\n"


@router.get("/runs/{run_id}/events")
async def run_events(run_id: uuid.UUID, request: Request) -> StreamingResponse:
    """Server-Sent Events: live agent progress. Replays from the DB for finished runs."""
    rid = str(run_id)

    async def stream():
        if not event_bus.has(rid):
            # Run not in memory (finished earlier or server restarted): replay persisted steps.
            with session_scope() as db:
                run = db.get(WorkflowRun, run_id)
                if run is None:
                    yield _sse({"type": "error", "error": "run not found"})
                    return
                for step in run.steps:
                    yield _sse({"type": f"node_{step.status}" if step.status != "running" else "node_started",
                                "node": step.node, "agent": step.agent, "duration_ms": step.duration_ms,
                                "summary": step.summary, "error": step.error})
                status = run.status
            if status in ("completed", "failed"):
                yield _sse({"type": "run_completed" if status == "completed" else "run_failed", "replayed": True})
                return
            # queued/running but not yet registered on the bus: wait briefly
            for _ in range(20):
                await asyncio.sleep(0.5)
                if event_bus.has(rid):
                    break
            else:
                return
        cursor = 0
        while True:
            if await request.is_disconnected():
                return
            events, done = event_bus.read(rid, cursor)
            for ev in events:
                yield _sse(ev)
            cursor += len(events)
            if done and not events:
                return
            if not events:
                await asyncio.to_thread(event_bus.wait, rid, cursor, 10.0)
                if not event_bus.read(rid, cursor)[0]:
                    yield ": keep-alive\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(db: Session = Depends(get_db)) -> list[dict]:
    return chat_service.list_conversations(db)


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(conversation_id: uuid.UUID, db: Session = Depends(get_db)):
    return chat_service.get_conversation(db, conversation_id)


@router.patch("/conversations/{conversation_id}", response_model=ConversationSummary)
def rename_conversation(conversation_id: uuid.UUID, body: RenameRequest, db: Session = Depends(get_db)):
    conv = chat_service.rename_conversation(db, conversation_id, body.title)
    return ConversationSummary(id=conv.id, title=conv.title, created_at=conv.created_at, updated_at=conv.updated_at,
                               message_count=len(conv.messages))


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    chat_service.delete_conversation(db, conversation_id)


@router.get("/messages/{message_id}", response_model=MessageOut)
def get_message(message_id: uuid.UUID, db: Session = Depends(get_db)):
    from app.core.exceptions import NotFoundError
    from app.models.entities import Message

    msg = db.get(Message, message_id)
    if msg is None:
        raise NotFoundError("Message not found.")
    return msg
