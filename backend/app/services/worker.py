"""Ingestion worker: polls the `ingestion_jobs` table and processes jobs.

Runs as a daemon thread inside the API process by default (simple, low memory),
or standalone with `python -m app.services.worker` for a separate process.
The Postgres job table with `FOR UPDATE SKIP LOCKED` makes both modes safe.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import update

from app.database.session import session_scope
from app.models.entities import Document, IngestionJob
from app.services import document_service

logger = logging.getLogger(__name__)
POLL_INTERVAL_S = 2.0


def recover_stale_jobs(older_than_minutes: int = 30) -> None:
    """Requeue jobs left in 'processing' by a crashed process."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=older_than_minutes)
    with session_scope() as db:
        stale = db.query(IngestionJob).filter(IngestionJob.status == "processing").all()
        for job in stale:
            started = job.started_at
            if started is not None and started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            if started is None or started < cutoff or older_than_minutes == 0:
                job.status = "queued"
                db.execute(update(Document).where(Document.id == job.document_id).values(status="queued"))


def run_once() -> bool:
    """Process one job if available. Returns True if a job was processed."""
    with session_scope() as db:
        job = document_service.claim_next_job(db)
        job_id = job.id if job else None
    if job_id is None:
        return False
    document_service.process_job(job_id)
    return True


class IngestionWorker:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        recover_stale_jobs(older_than_minutes=0)  # single-process mode: anything "processing" is stale
        self._thread = threading.Thread(target=self._loop, name="ingestion-worker", daemon=True)
        self._thread.start()
        logger.info("Ingestion worker started")

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                if not run_once():
                    self._stop.wait(POLL_INTERVAL_S)
            except Exception:  # noqa: BLE001 - keep the worker alive
                logger.exception("Worker iteration failed")
                self._stop.wait(POLL_INTERVAL_S)


if __name__ == "__main__":
    from app.core.config import get_settings
    from app.core.logging import configure_logging
    from app.database.session import create_all

    configure_logging(get_settings().log_level)
    create_all()
    recover_stale_jobs()
    logger.info("Standalone ingestion worker running")
    while True:
        if not run_once():
            time.sleep(POLL_INTERVAL_S)
