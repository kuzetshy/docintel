"""Load documents from disk, choosing a parser by file extension."""

import hashlib
from pathlib import Path

from docintel.ingestion.markdown import parse_blocks, parse_title
from docintel.ingestion.models import Document
from docintel.ingestion.pdf import parse_pdf

TEXT_SUFFIXES = {".md", ".txt"}
SUPPORTED_SUFFIXES = TEXT_SUFFIXES | {".pdf"}


def _load_text(path: Path) -> Document:
    text = path.read_text(encoding="utf-8").strip()
    return Document(
        id=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        title=parse_title(text) or path.stem,
        source=path.name,
        blocks=parse_blocks(text),
    )


def _load_pdf(path: Path) -> Document:
    title, blocks = parse_pdf(path)
    return Document(
        id=hashlib.sha256(path.read_bytes()).hexdigest(),
        title=title or path.stem,
        source=path.name,
        blocks=blocks,
    )


def load_document(path: Path) -> Document:
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        return _load_text(path)
    if suffix == ".pdf":
        return _load_pdf(path)
    raise ValueError(f"unsupported file type: {path.name}")


def load_directory(directory: Path) -> list[Document]:
    """Load every supported file in a directory, sorted by name."""
    if not directory.is_dir():
        raise NotADirectoryError(directory)
    paths = sorted(
        p
        for p in directory.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES
    )
    return [load_document(p) for p in paths]
