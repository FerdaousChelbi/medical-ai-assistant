"""Workflow tracing: live events (for SSE) + persisted agent steps.

Only observable execution facts are traced (node, status, duration, concise
output summary, supervisor decisions). No chain-of-thought is recorded.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from app.database.session import session_scope
from app.models.entities import AgentStep

logger = logging.getLogger(__name__)

AGENT_LABELS = {
    "analysis": "Information Analysis Agent",
    "supervisor": "Supervisor",
    "rag_agent": "Medical RAG Agent",
    "research_agent": "Medical Research Agent",
    "merge_evidence": "Supervisor",
    "evidence_assessment": "Verification Agent",
    "query_refinement": "Supervisor",
    "synthesis": "Synthesis Agent",
    "claim_verification": "Verification Agent",
    "finalize": "Synthesis Agent",
    "safety_response": "Supervisor",
    "clarification": "Information Analysis Agent",
}


class EventBus:
    """In-memory, thread-safe event log per run, consumed by SSE endpoints."""

    def __init__(self) -> None:
        self._events: dict[str, list[dict[str, Any]]] = {}
        self._done: dict[str, bool] = {}
        self._cond = threading.Condition()

    def open(self, run_id: str) -> None:
        with self._cond:
            self._events.setdefault(run_id, [])
            self._done[run_id] = False

    def publish(self, run_id: str, event: dict[str, Any]) -> None:
        with self._cond:
            events = self._events.setdefault(run_id, [])
            event = {"seq": len(events), "ts": datetime.now(timezone.utc).isoformat(), **event}
            events.append(event)
            self._cond.notify_all()

    def close(self, run_id: str) -> None:
        with self._cond:
            self._done[run_id] = True
            self._cond.notify_all()

    def has(self, run_id: str) -> bool:
        with self._cond:
            return run_id in self._events

    def read(self, run_id: str, since: int) -> tuple[list[dict[str, Any]], bool]:
        with self._cond:
            return list(self._events.get(run_id, [])[since:]), self._done.get(run_id, True)

    def wait(self, run_id: str, since: int, timeout: float) -> None:
        with self._cond:
            if len(self._events.get(run_id, [])) <= since and not self._done.get(run_id, True):
                self._cond.wait(timeout)

    def forget(self, run_id: str) -> None:
        with self._cond:
            self._events.pop(run_id, None)
            self._done.pop(run_id, None)


event_bus = EventBus()


class RunTracer:
    """Records node lifecycle events to the bus and the `agent_steps` table."""

    def __init__(self, run_id: str, persist: bool = True) -> None:
        self.run_id = run_id
        self.persist = persist
        self._open_steps: dict[str, tuple[uuid.UUID, float]] = {}
        self.steps: list[dict[str, Any]] = []

    def _save(self, step_id: uuid.UUID, **fields: Any) -> None:
        if not self.persist:
            return
        try:
            with session_scope() as db:
                step = db.get(AgentStep, step_id)
                if step is None:
                    db.add(AgentStep(id=step_id, run_id=uuid.UUID(self.run_id), **fields))
                else:
                    for k, v in fields.items():
                        setattr(step, k, v)
        except Exception:  # noqa: BLE001 - tracing must never break the workflow
            logger.exception("Could not persist agent step")

    def started(self, node: str, attempt: int = 1) -> None:
        step_id = uuid.uuid4()
        self._open_steps[node] = (step_id, time.perf_counter())
        agent = AGENT_LABELS.get(node, node)
        event_bus.publish(self.run_id, {"type": "node_started", "node": node, "agent": agent, "attempt": attempt})
        self._save(step_id, node=node, agent=agent, status="running", attempt=attempt, summary={})

    def finished(self, node: str, status: str, summary: dict[str, Any] | None = None, error: str | None = None) -> None:
        step_id, t0 = self._open_steps.pop(node, (uuid.uuid4(), time.perf_counter()))
        duration_ms = int((time.perf_counter() - t0) * 1000)
        agent = AGENT_LABELS.get(node, node)
        record = {"node": node, "agent": agent, "status": status, "duration_ms": duration_ms,
                  "summary": summary or {}, "error": error}
        self.steps.append(record)
        event_bus.publish(self.run_id, {"type": f"node_{status}", **record})
        self._save(step_id, status=status, duration_ms=duration_ms, summary=summary or {}, error=error)
        logger.info("node %s %s", node, status, extra={"run_id": self.run_id, "node": node, "duration_ms": duration_ms})

    def decision(self, decision: str, reason: str, **details: Any) -> None:
        event_bus.publish(self.run_id, {"type": "decision", "agent": "Supervisor", "decision": decision,
                                        "reason": reason, **details})
