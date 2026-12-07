"""Parse Word (.docx) files into blocks.

A .docx file is a zip archive with XML inside. Unlike PDF it stores real
structure (paragraphs, heading styles) but no page numbers: Word computes
those when it displays the file. Known limits: text boxes, headers, footers,
footnotes and automatic list numbers are not read.
"""

import re
from collections.abc import Iterator
from pathlib import Path
from zipfile import BadZipFile

import docx
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.ns import qn
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.text.paragraph import Paragraph

from docintel.ingestion.errors import DocumentLoadError
from docintel.ingestion.models import Block
from docintel.ingestion.tables import table_lines

_HEADING_RE = re.compile(r"heading ([1-9])", re.IGNORECASE)
# python-docx reports this title when the file has no metadata at all.
_PLACEHOLDER_TITLE = "Word Document"
_TOC_RE = re.compile(r"toc (\d|heading)", re.IGNORECASE)

# `Paragraph.text` misses text inserted with tracked changes and inline content
# controls, so collect text nodes ourselves. Deleted text is stored in a
# different tag (w:delText); the old copy of moved text is in w:moveFrom.
_VISIBLE = "[not(ancestor::w:moveFrom) and not(ancestor::w:txbxContent)]"
_TEXT_XPATH = " | ".join(
    f".//w:r/w:{tag}{_VISIBLE}" for tag in ("t", "tab", "br", "cr", "noBreakHyphen")
)


def _children(parent: BaseOxmlElement, *tags: str) -> Iterator[BaseOxmlElement]:
    """Children with these tags, in order, including inside content controls."""
    wanted = {qn(tag) for tag in tags}
    for child in parent.iterchildren():
        if child.tag in wanted:
            yield child
        elif child.tag == qn("w:sdt"):
            for content in child.iterchildren(qn("w:sdtContent")):
                yield from _children(content, *tags)


def _text(paragraph: BaseOxmlElement) -> str:
    parts: list[str] = []
    for node in paragraph.xpath(_TEXT_XPATH):
        if node.tag == qn("w:t"):
            parts.append(node.text or "")
        else:
            parts.append("-" if node.tag == qn("w:noBreakHyphen") else " ")
    return " ".join("".join(parts).split())


def _table_rows(table: BaseOxmlElement) -> list[list[str]]:
    """Cell texts as a grid, with merged cells expanded.

    Across: the text goes to the first column, the rest are empty.
    Down: the text is repeated, so every row stays complete on its own.
    """
    rows: list[list[str]] = []
    for tr in _children(table, "w:tr"):
        row: list[str] = []
        for tc in _children(tr, "w:tc"):
            column = len(row)
            # vMerge without val="restart" continues the cell above.
            if tc.xpath("./w:tcPr/w:vMerge[not(@w:val='restart')]"):
                above = rows[-1] if rows else []
                text = above[column] if column < len(above) else ""
            else:
                text = " ".join(_text(p) for p in tc.iter(qn("w:p")))
            span = tc.xpath("./w:tcPr/w:gridSpan/@w:val")
            row += [text] + [""] * (int(span[0]) - 1 if span else 0)
        rows.append(row)
    return rows


def _style_names(paragraph: Paragraph) -> list[str]:
    """The paragraph's style and the styles it is based on, nearest first."""
    names: list[str] = []
    style = paragraph.style
    while style is not None:
        names.append(style.name or "")
        style = style.base_style
    return names


def _heading_level(style_names: list[str]) -> int | None:
    for name in style_names:
        if match := _HEADING_RE.fullmatch(name):
            return int(match.group(1))
    return None


def parse_docx(path: Path) -> tuple[str | None, tuple[Block, ...]]:
    """Return the title (if any) and one block per paragraph or table row.

    A block's section is the path of headings above it: "Terms > Payment".
    """
    try:
        document = docx.Document(str(path))
    except (PackageNotFoundError, BadZipFile, SyntaxError, KeyError, ValueError) as e:
        # SyntaxError: the parent class of lxml's XMLSyntaxError (broken XML).
        raise DocumentLoadError(
            f"{path.name}: damaged or password-protected DOCX"
        ) from e

    title = document.core_properties.title.strip()
    if title == _PLACEHOLDER_TITLE:
        title = ""
    title_from_text: str | None = None
    headings: list[tuple[int, str]] = []
    blocks: list[Block] = []
    for element in _children(document.element.body, "w:p", "w:tbl"):
        section = " > ".join(heading for _, heading in headings) or None
        if element.tag == qn("w:tbl"):
            blocks += [
                Block(text=line, section=section)
                for line in table_lines(_table_rows(element))
            ]
            continue

        text = _text(element)
        if not text:
            continue
        names = _style_names(Paragraph(element, document))
        level = _heading_level(names)
        if any(_TOC_RE.fullmatch(name) for name in names):
            continue  # table of contents: repeats the headings
        if title_from_text is None and "Title" in names:
            title_from_text = text
        elif level is not None:
            # A new heading closes every open heading of its level or deeper.
            headings = [h for h in headings if h[0] < level]
            headings.append((level, text))
        else:
            blocks.append(Block(text=text, section=section))

    if not blocks:
        raise DocumentLoadError(f"{path.name}: no text found")
    # The visible title is more reliable than metadata, which is often stale.
    return title_from_text or title or None, tuple(blocks)
