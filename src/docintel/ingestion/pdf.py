"""Parse PDF files into blocks. Scanned pages go through OCR.

A PDF stores characters with coordinates, not words or paragraphs, so lines
and spaces are reconstructed from positions. Known limits: columns are read
straight across, headings are not detected (blocks have no section), and only
tables with ruled lines are recognised; others are read as plain lines. On
scanned pages no tables are recognised.
"""

import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

import pdfplumber
from pdfplumber.page import Page
from pdfplumber.utils.exceptions import PdfminerException

from docintel.ingestion import ocr
from docintel.ingestion.errors import DocumentLoadError, OcrError
from docintel.ingestion.models import Block
from docintel.ingestion.tables import find_header, table_lines

# A gap wider than this share of the font size is a space. pdfplumber's default
# is a fixed 3pt, which glues words together in tightly set (LaTeX) documents.
_SPACE_RATIO = 0.15
# A first or last line found on at least this share of pages is a header/footer.
_REPEATED_SHARE = 0.5
_MIN_PAGES_FOR_HEADERS = 3
# Tables whose edges differ by less than this are aligned.
_ALIGNMENT_PT = 3.0
# A page with a picture and fewer characters than this is treated as a scan. Not
# zero: scanners and archives often stamp a page number over the picture.
_MIN_TEXT_CHARS = 20
# Keeps a poster-sized page from being rendered into gigabytes.
_MAX_IMAGE_PX = 5000


class _Line(NamedTuple):
    top: float  # distance from the top of the page
    text: str


class _Table(NamedTuple):
    top: float
    left: float
    right: float
    rows: list[list[str | None]]

    def continues(self, other: "_Table") -> bool:
        """Same place and number of columns: likely one table cut by a page end."""
        return (
            len(self.rows[0]) == len(other.rows[0])
            and abs(self.left - other.left) < _ALIGNMENT_PT
            and abs(self.right - other.right) < _ALIGNMENT_PT
        )


_Item = _Line | _Table


def _is_horizontal(obj: dict[str, Any]) -> bool:
    return obj["object_type"] != "char" or bool(obj["upright"])


def _is_inside(obj: dict[str, Any], bbox: tuple[float, float, float, float]) -> bool:
    x = (obj["x0"] + obj["x1"]) / 2
    y = (obj["top"] + obj["bottom"]) / 2
    left, top, right, bottom = bbox
    return bool(left <= x <= right and top <= y <= bottom)


def _is_scan(page: Page) -> bool:
    text_chars = sum(1 for char in page.chars if not char["text"].isspace())
    return bool(page.images) and text_chars < _MIN_TEXT_CHARS


def _ocr_items(page: Page) -> list[_Item]:
    inches = max(float(page.width), float(page.height)) / 72
    resolution = min(ocr.DPI, _MAX_IMAGE_PX / inches)
    image = page.to_image(resolution=resolution).original
    lines = ocr.recognize(image)
    # Tesseract returns lines in reading order: the index stands in for `top`.
    return [_Line(float(index), text) for index, text in enumerate(lines)]


def _page_items(page: Page) -> list[_Item]:
    """Text lines and tables of a page, top to bottom."""
    if _is_scan(page):
        return _ocr_items(page)

    # Rotated text (figure labels, margin stamps) comes out as garbage: drop it.
    page = page.filter(_is_horizontal)

    items: list[_Item] = []
    bboxes = []
    for table in page.find_tables():
        rows = table.extract(x_tolerance_ratio=_SPACE_RATIO)
        if len(rows) < 2 or len(rows[0]) < 2:
            continue  # a frame around text or a figure, not a table
        left, top, right, _ = table.bbox
        items.append(_Table(top, left, right, rows))
        bboxes.append(table.bbox)

    # Everything outside the tables, so that no text is read twice.
    rest = page.filter(
        lambda obj: (
            obj["object_type"] != "char"
            or not any(_is_inside(obj, bbox) for bbox in bboxes)
        )
    )
    for line in rest.extract_text_lines(
        x_tolerance_ratio=_SPACE_RATIO, return_chars=False
    ):
        if text := line["text"].strip():
            items.append(_Line(line["top"], text))

    return sorted(items, key=lambda item: item.top)


def _pattern(line: str) -> str:
    """Make "Page 5" and "Page 6" compare as equal."""
    return re.sub(r"\d+", "#", line)


def _strip_headers_and_footers(pages: list[list[_Item]]) -> list[list[_Item]]:
    """Drop first and last text lines that repeat across pages (never tables)."""
    if len(pages) < _MIN_PAGES_FOR_HEADERS:
        return pages

    def patterns(position: int) -> set[str]:
        edge = [items[position] for items in pages if items]
        counts = Counter(_pattern(i.text) for i in edge if isinstance(i, _Line))
        return {p for p, n in counts.items() if n >= len(pages) * _REPEATED_SHARE}

    def repeats(item: _Item, known: set[str]) -> bool:
        return isinstance(item, _Line) and _pattern(item.text) in known

    headers, footers = patterns(0), patterns(-1)
    result: list[list[_Item]] = []
    for items in pages:
        body = items
        if body and repeats(body[0], headers):
            body = body[1:]
        if body and repeats(body[-1], footers):
            body = body[:-1]
        result.append(body)
    return result


def _blocks(pages: list[list[_Item]]) -> Iterator[Block]:
    page_end: _Item | None = None  # last item of the previous page
    header: list[str] | None = None  # column names of the latest table
    for number, items in enumerate(pages, start=1):
        for position, item in enumerate(items):
            if isinstance(item, _Line):
                yield Block(text=item.text, page=number)
                continue
            continued = (
                position == 0
                and isinstance(page_end, _Table)
                and item.continues(page_end)
            )
            if not continued:
                header = find_header(item.rows)
            for text in table_lines(item.rows, header):
                yield Block(text=text, page=number)
        page_end = items[-1] if items else None


def parse_pdf(path: Path) -> tuple[str | None, tuple[Block, ...]]:
    """Return the title from the PDF metadata (if any) and one block per line.

    A table row counts as a line.
    """
    try:
        with pdfplumber.open(path) as pdf:
            raw_title = pdf.metadata.get("Title")
            pages: list[list[_Item]] = []
            for page in pdf.pages:
                pages.append(_page_items(page))
                page.close()  # free the page's cached characters
    except OcrError as exc:
        raise DocumentLoadError(f"{path.name}: {exc}") from exc
    except PdfminerException as exc:
        raise DocumentLoadError(
            f"{path.name}: damaged or password-protected PDF"
        ) from exc

    blocks = tuple(_blocks(_strip_headers_and_footers(pages)))
    title = raw_title.strip() if isinstance(raw_title, str) else ""
    return title or None, blocks
