"""Parse PDF files that have a text layer into blocks.

A PDF stores characters with coordinates, not words or paragraphs, so lines
and spaces are reconstructed from positions. Known limits: columns are read
straight across, and headings are not detected (blocks have no section).
"""

import re
from collections import Counter
from pathlib import Path
from typing import Any

import pdfplumber
from pdfplumber.page import Page
from pdfplumber.utils.exceptions import PdfminerException

from docintel.ingestion.errors import DocumentLoadError
from docintel.ingestion.models import Block

# A gap wider than this share of the font size is a space. pdfplumber's default
# is a fixed 3pt, which glues words together in tightly set (LaTeX) documents.
_SPACE_RATIO = 0.15
# A first or last line found on at least this share of pages is a header/footer.
_REPEATED_SHARE = 0.5
_MIN_PAGES_FOR_HEADERS = 3


def _is_horizontal(obj: dict[str, Any]) -> bool:
    return obj["object_type"] != "char" or bool(obj["upright"])


def _page_lines(page: Page) -> list[str]:
    # Rotated text (figure labels, margin stamps) comes out as garbage: drop it.
    text = page.filter(_is_horizontal).extract_text(x_tolerance_ratio=_SPACE_RATIO)
    return [line.strip() for line in text.splitlines() if line.strip()]


def _pattern(line: str) -> str:
    """Make "Page 5" and "Page 6" compare as equal."""
    return re.sub(r"\d+", "#", line)


def _strip_headers_and_footers(pages: list[list[str]]) -> list[list[str]]:
    """Drop first and last lines that repeat across pages."""
    if len(pages) < _MIN_PAGES_FOR_HEADERS:
        return pages
    needed = len(pages) * _REPEATED_SHARE
    first = Counter(_pattern(lines[0]) for lines in pages if lines)
    last = Counter(_pattern(lines[-1]) for lines in pages if lines)

    result: list[list[str]] = []
    for lines in pages:
        body = lines
        if body and first[_pattern(body[0])] >= needed:
            body = body[1:]
        if body and last[_pattern(body[-1])] >= needed:
            body = body[:-1]
        result.append(body)
    return result


def parse_pdf(path: Path) -> tuple[str | None, tuple[Block, ...]]:
    """Return the title from the PDF metadata (if any) and one block per line."""
    try:
        with pdfplumber.open(path) as pdf:
            raw_title = pdf.metadata.get("Title")
            pages = []
            for page in pdf.pages:
                pages.append(_page_lines(page))
                page.close()  # free the page's cached characters
    except PdfminerException as exc:
        raise DocumentLoadError(
            f"{path.name}: damaged or password-protected PDF"
        ) from exc

    blocks = tuple(
        Block(text=line, page=number)
        for number, lines in enumerate(_strip_headers_and_footers(pages), start=1)
        for line in lines
    )
    if not blocks:
        raise DocumentLoadError(f"{path.name}: no text layer, probably a scan")
    title = raw_title.strip() if isinstance(raw_title, str) else ""
    return title or None, blocks
