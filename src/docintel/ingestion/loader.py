"""Load documents from disk, choosing a parser by file extension."""

import hashlib
from collections.abc import Callable
from pathlib import Path

from docintel.ingestion.docx import parse_docx
from docintel.ingestion.errors import DocumentLoadError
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
    """Parse one file. Raises DocumentLoadError if it has no usable content."""
    parser = PARSERS.get(path.suffix.lower())
    if parser is None:
        raise DocumentLoadError(f"{path.name}: unsupported file type")
    title, blocks = parser(path)
    if not blocks:
        raise DocumentLoadError(f"{path.name}: no text found")
    return Document(
        id=hashlib.sha256(path.read_bytes()).hexdigest(),
        title=title or path.stem,
        source=path.name,
        blocks=blocks,
    )


def list_files(directory: Path) -> tuple[list[Path], list[Path]]:
    """Files in a directory, sorted by name: (supported, unsupported)."""
    if not directory.is_dir():
        raise NotADirectoryError(directory)
    supported: list[Path] = []
    unsupported: list[Path] = []
    for path in sorted(directory.iterdir()):
        # Word keeps a hidden "~$name.docx" lock file next to an open document.
        if not path.is_file() or path.name.startswith((".", "~$")):
            continue
        known = path.suffix.lower() in PARSERS
        (supported if known else unsupported).append(path)
    return supported, unsupported
