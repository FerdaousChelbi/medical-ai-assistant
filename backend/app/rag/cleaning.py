"""Text cleaning for extracted pages.

Removes repeated headers/footers and page numbers, repairs hyphenation and
whitespace, and (optionally) drops the bibliography section, which otherwise
pollutes retrieval with citation strings.
"""

from __future__ import annotations

import re
from collections import Counter

from app.rag.extraction import PageText

_PAGE_NUMBER = re.compile(r"^\s*(page\s*)?\d{1,4}(\s*(of|/)\s*\d{1,4})?\s*$", re.IGNORECASE)
_REFERENCES_HEADING = re.compile(r"^\s*(\d+\.?\s*)?(references|bibliography|literature cited)\s*$", re.IGNORECASE)
_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
_MULTI_SPACE = re.compile(r"[ \t ]+")
_MULTI_NEWLINE = re.compile(r"\n{3,}")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _normalise_line(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


EDGE_LINES = 3  # headers/footers live in the first/last lines of a page


def _edge_lines(text: str) -> list[str]:
    lines = [l for l in text.splitlines() if l.strip()]
    return lines[:EDGE_LINES] + lines[-EDGE_LINES:]


def find_repeated_lines(pages: list[PageText], min_ratio: float = 0.5) -> set[str]:
    """Edge lines (digits normalised) occurring on at least `min_ratio` of pages: headers/footers.

    Only the first/last lines of each page are considered, so body sentences that
    merely differ by a number are never mistaken for running headers.
    """
    if len(pages) < 3:
        return set()
    counter: Counter[str] = Counter()
    for page in pages:
        counter.update({_normalise_line(l) for l in _edge_lines(page.text)})
    threshold = max(2, int(len(pages) * min_ratio))
    return {line for line, count in counter.items() if count >= threshold and len(line) < 120}


def clean_text(text: str) -> str:
    text = _CONTROL.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _HYPHEN_BREAK.sub(r"\1\2", text)
    text = _MULTI_SPACE.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = _MULTI_NEWLINE.sub("\n\n", text)
    return text.strip()


def clean_pages(pages: list[PageText], drop_references: bool = True) -> list[PageText]:
    repeated = find_repeated_lines(pages)
    cleaned: list[PageText] = []
    in_references = False
    for page in pages:
        kept: list[str] = []
        lines = page.text.splitlines()
        nonempty = [i for i, l in enumerate(lines) if l.strip()]
        edge_idx = set(nonempty[:EDGE_LINES] + nonempty[-EDGE_LINES:])
        for i, line in enumerate(lines):
            if in_references:
                break
            if drop_references and _REFERENCES_HEADING.match(line):
                in_references = True
                break
            if _PAGE_NUMBER.match(line) or (i in edge_idx and _normalise_line(line) in repeated):
                continue
            kept.append(line)
        cleaned.append(PageText(number=page.number, text=clean_text("\n".join(kept)), ocr=page.ocr))
        if in_references:
            break
    return [p for p in cleaned if p.text]
