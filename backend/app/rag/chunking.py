"""Section-aware, page-aware chunking.

Paragraphs are accumulated into chunks of roughly `target_chars` characters
(≈ 250–300 tokens, comfortably below the 512-token limit of small embedding
models) with a one-paragraph overlap. Each chunk keeps its section heading and
page range so citations can point to an exact location.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.rag.extraction import PageText

_NUMBERED_HEADING = re.compile(r"^(\d+(\.\d+)*\.?)\s+[A-Z][^.]{2,80}$")
_KNOWN_HEADINGS = {
    "abstract", "background", "introduction", "methods", "materials and methods", "results",
    "discussion", "conclusion", "conclusions", "summary", "recommendations", "key messages",
    "key facts", "overview", "treatment", "diagnosis", "epidemiology", "management", "symptoms",
    "prevention", "risk factors", "limitations",
}


@dataclass
class Paragraph:
    text: str
    page: int
    section: str | None


@dataclass
class Chunk:
    index: int
    text: str
    page_start: int
    page_end: int
    section: str | None

    def chunk_id(self, document_id: str) -> str:
        return hashlib.sha1(f"{document_id}:{self.index}".encode()).hexdigest()[:32]


def is_heading(line: str) -> bool:
    stripped = line.strip().rstrip(":")
    if not stripped or len(stripped) > 90:
        return False
    if stripped.lower() in _KNOWN_HEADINGS:
        return True
    if _NUMBERED_HEADING.match(stripped):
        return True
    words = stripped.split()
    # Short ALL-CAPS lines are usually headings
    return len(words) <= 8 and stripped.isupper() and any(c.isalpha() for c in stripped)


def split_paragraphs(pages: list[PageText]) -> list[Paragraph]:
    paragraphs: list[Paragraph] = []
    section: str | None = None
    for page in pages:
        for block in re.split(r"\n\s*\n", page.text):
            lines = [l for l in block.split("\n") if l.strip()]
            if not lines:
                continue
            # A heading line at the top of a block starts a new section
            if is_heading(lines[0]):
                section = lines[0].strip().rstrip(":")
                lines = lines[1:]
                if not lines:
                    continue
            text = " ".join(l.strip() for l in lines)
            if len(text) >= 20:
                paragraphs.append(Paragraph(text=text, page=page.number, section=section))
    return paragraphs


def _split_long(text: str, max_chars: int) -> list[str]:
    """Split an oversized paragraph on sentence boundaries."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    parts, current = [], ""
    for sentence in sentences:
        if current and len(current) + len(sentence) + 1 > max_chars:
            parts.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    # Hard cut for pathological text without punctuation
    return [p[i : i + max_chars] for p in parts for i in range(0, len(p), max_chars)]


def chunk_pages(pages: list[PageText], target_chars: int = 1100, max_chars: int = 1600) -> list[Chunk]:
    paragraphs: list[Paragraph] = []
    for p in split_paragraphs(pages):
        if len(p.text) > max_chars:
            paragraphs.extend(Paragraph(t, p.page, p.section) for t in _split_long(p.text, max_chars))
        else:
            paragraphs.append(p)

    chunks: list[Chunk] = []
    current: list[Paragraph] = []

    def flush() -> None:
        if not current:
            return
        text = "\n".join(p.text for p in current)
        section = next((p.section for p in current if p.section), None)
        chunks.append(
            Chunk(index=len(chunks), text=text, page_start=current[0].page, page_end=current[-1].page, section=section)
        )

    for para in paragraphs:
        size = sum(len(p.text) for p in current)
        section_changed = bool(current) and para.section != current[-1].section
        if current and (size + len(para.text) > target_chars or section_changed):
            flush()
            # one-paragraph overlap for continuity, unless the section changed
            overlap = current[-1] if not section_changed and len(current[-1].text) < target_chars // 2 else None
            current = [overlap] if overlap else []
        current.append(para)
    flush()
    return chunks
