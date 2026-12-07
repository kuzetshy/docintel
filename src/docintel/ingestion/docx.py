"""Parse Word (.docx) files into blocks.

A .docx file is a zip archive with XML inside. Unlike PDF it stores real
structure (paragraphs, heading styles) but no page numbers: Word computes
those when it displays the file. Known limits: tables, text boxes, headers,
footers, footnotes and automatic list numbers are not read.
"""

import re
from collections.abc import Iterator
from pathlib import Path
from zipfile import BadZipFile

import docx
from docx.document import Document as WordDocument
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.ns import qn
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.text.paragraph import Paragraph

from docintel.ingestion.errors import DocumentLoadError
from docintel.ingestion.models import Block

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


def _paragraphs(parent: BaseOxmlElement, document: WordDocument) -> Iterator[Paragraph]:
    """Body paragraphs in order, including those inside content controls."""
    for child in parent.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:sdt"):
            for content in child.iterchildren(qn("w:sdtContent")):
                yield from _paragraphs(content, document)


def _text(paragraph: Paragraph) -> str:
    parts: list[str] = []
    for node in paragraph._p.xpath(_TEXT_XPATH):
        if node.tag == qn("w:t"):
            parts.append(node.text or "")
        else:
            parts.append("-" if node.tag == qn("w:noBreakHyphen") else " ")
    return " ".join("".join(parts).split())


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
    """Return the title (if any) and one block per paragraph.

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
    for paragraph in _paragraphs(document.element.body, document):
        text = _text(paragraph)
        if not text:
            continue
        names = _style_names(paragraph)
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
            section = " > ".join(heading for _, heading in headings) or None
            blocks.append(Block(text=text, section=section))

    if not blocks:
        raise DocumentLoadError(f"{path.name}: no text found")
    # The visible title is more reliable than metadata, which is often stale.
    return title_from_text or title or None, tuple(blocks)
