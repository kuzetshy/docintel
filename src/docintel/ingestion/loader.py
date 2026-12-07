"""Load documents from disk, choosing a parser by file extension."""

import hashlib
from collections.abc import Callable
from pathlib import Path

from docintel.ingestion.docx import parse_docx
from docintel.ingestion.markdown import parse_text_file
from docintel.ingestion.models import Block, Document
from docintel.ingestion.pdf import parse_pdf

# A parser returns the document title, if it found one, and the blocks.
Parser = Callable[[Path], tuple[str | None, tuple[Block, ...]]]

PARSERS: dict[str, Parser] = {
    ".md": parse_text_file,
    ".txt": parse_text_file,
    ".pdf": parse_pdf,
    ".docx": parse_docx,
}


def load_document(path: Path) -> Document:
    parser = PARSERS.get(path.suffix.lower())
    if parser is None:
        raise ValueError(f"unsupported file type: {path.name}")
    title, blocks = parser(path)
    return Document(
        id=hashlib.sha256(path.read_bytes()).hexdigest(),
        title=title or path.stem,
        source=path.name,
        blocks=blocks,
    )


def _is_supported(path: Path) -> bool:
    # Word keeps a hidden "~$name.docx" lock file next to an open document.
    return (
        path.is_file()
        and path.suffix.lower() in PARSERS
        and not path.name.startswith("~$")
    )


def load_directory(directory: Path) -> list[Document]:
    """Load every supported file in a directory, sorted by name."""
    if not directory.is_dir():
        raise NotADirectoryError(directory)
    return [load_document(p) for p in sorted(directory.iterdir()) if _is_supported(p)]
