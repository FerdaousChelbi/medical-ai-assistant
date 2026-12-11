"""Report generation and PDF export endpoints."""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.database.session import get_db
from app.schemas.api import ReportCreateRequest, ReportOut, ReportSummary
from app.services import report_service

router = APIRouter(prefix="/reports", tags=["reports"])


@router.post("", response_model=ReportOut, status_code=201)
def create_report(body: ReportCreateRequest, db: Session = Depends(get_db)):
    return report_service.create_report(db, body.message_id)


@router.get("", response_model=list[ReportSummary])
def list_reports(db: Session = Depends(get_db)):
    return report_service.list_reports(db)


@router.get("/{report_id}", response_model=ReportOut)
def get_report(report_id: uuid.UUID, db: Session = Depends(get_db)):
    return report_service.get_report(db, report_id)


@router.get("/{report_id}/pdf")
def download_pdf(report_id: uuid.UUID, db: Session = Depends(get_db)) -> FileResponse:
    report = report_service.get_report(db, report_id)
    if not report.pdf_path or not Path(report.pdf_path).exists():
        raise NotFoundError("PDF file not found for this report.")
    slug = re.sub(r"[^A-Za-z0-9]+", "-", report.title)[:60].strip("-") or "report"
    return FileResponse(report.pdf_path, media_type="application/pdf", filename=f"{slug}.pdf")


@router.delete("/{report_id}", status_code=204)
def delete_report(report_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    report_service.delete_report(db, report_id)
