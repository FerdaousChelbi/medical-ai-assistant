"""Document text extraction (PDF via PyMuPDF, OCR fallback; plain text/Markdown)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# A page with fewer extractable characters than this is treated as scanned.
MIN_TEXT_CHARS_PER_PAGE = 40


@dataclass
class PageText:
    number: int  # 1-based page number
    text: str
    ocr: bool = False


@dataclass
class ExtractedDocument:
    pages: list[PageText]
    page_count: int
    metadata: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def ocr_pages(self) -> int:
        return sum(1 for p in self.pages if p.ocr)

    @property
    def total_chars(self) -> int:
        return sum(len(p.text) for p in self.pages)


def _ocr_page(page: pymupdf.Page, languages: str) -> str:
    """OCR a page with PyMuPDF's Tesseract integration. Raises if Tesseract is missing."""
    textpage = page.get_textpage_ocr(language=languages.replace(",", "+"), dpi=200, full=True)
    return page.get_text("text", textpage=textpage)


def extract_pdf(path: Path) -> ExtractedDocument:
    settings = get_settings()
    warnings: list[str] = []
    pages: list[PageText] = []
    ocr_available = settings.ocr_enabled
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("PDF is encrypted / password-protected.")
        meta = {k: v for k, v in (doc.metadata or {}).items() if v}
        for index, page in enumerate(doc):
            text = page.get_text("text", sort=True) or ""
            used_ocr = False
            if len(text.strip()) < MIN_TEXT_CHARS_PER_PAGE and page.get_images() and ocr_available:
                try:
                    text = _ocr_page(page, settings.ocr_languages)
                    used_ocr = True
                except Exception as exc:  # Tesseract not installed / language data missing
                    ocr_available = False
                    warnings.append(f"OCR unavailable ({exc.__class__.__name__}); scanned pages were skipped.")
                    logger.warning("OCR failed on page %s of %s: %s", index + 1, path.name, exc)
            pages.append(PageText(number=index + 1, text=text, ocr=used_ocr))
        page_count = doc.page_count
    return ExtractedDocument(pages=pages, page_count=page_count, metadata=meta, warnings=warnings)


def extract_text_file(path: Path) -> ExtractedDocument:
    text = path.read_text(encoding="utf-8", errors="replace")
    return ExtractedDocument(pages=[PageText(number=1, text=text)], page_count=1)


def extract(path: Path, content_type: str) -> ExtractedDocument:
    if content_type == "application/pdf" or path.suffix.lower() == ".pdf":
        return extract_pdf(path)
    return extract_text_file(path)
