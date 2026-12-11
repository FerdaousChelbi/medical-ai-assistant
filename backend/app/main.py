"""FastAPI application entry point."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import chat, documents, reports, research, system
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import configure_logging
from app.database.session import create_all

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    create_all()
    from app.services.chat_service import recover_interrupted_runs

    interrupted = recover_interrupted_runs()
    if interrupted:
        logger.warning("Marked %s interrupted workflow run(s) as failed", interrupted)
    worker = None
    if settings.ingestion_worker_enabled:
        from app.services.worker import IngestionWorker

        worker = IngestionWorker()
        worker.start()
    logger.info("Application started (env=%s)", settings.app_env)
    yield
    if worker:
        worker.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Evidence-based medical information retrieval with a LangGraph multi-agent workflow. "
                    "Research support only — not for diagnosis or treatment decisions.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"error": exc.code, "detail": exc.message})

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": e.get("loc"), "msg": e.get("msg")} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"error": "validation_failed", "detail": errors})

    @app.exception_handler(Exception)
    async def unhandled_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error: %s", exc)
        return JSONResponse(status_code=500, content={"error": "internal_error", "detail": "Internal server error."})

    for router in (system.router, chat.router, documents.router, research.router, reports.router):
        app.include_router(router, prefix="/api")
    return app


app = create_app()
