"""Ingestion pipeline: load -> chunk -> embed -> store."""

import asyncio
import logging
from pathlib import Path

from pydantic import BaseModel

from docintel.ingestion.chunker import chunk_document
from docintel.ingestion.errors import DocumentLoadError
from docintel.ingestion.loader import list_files, load_document
from docintel.ingestion.models import Document
from docintel.llm import Embedder
from docintel.retrieval.store import VectorStore

logger = logging.getLogger(__name__)


class FailedFile(BaseModel):
    source: str
    reason: str


class IngestReport(BaseModel):
    documents: int = 0
    chunks: int = 0
    failed: list[FailedFile] = []
    unsupported: list[str] = []


def _load(path: Path) -> Document | FailedFile:
    """Load a file; whatever is wrong with it must not stop the other files."""
    try:
        return load_document(path)
    except DocumentLoadError as exc:
        return FailedFile(source=path.name, reason=str(exc))
    except Exception as exc:
        # Parsing libraries can raise anything on malformed input. Unlike the
        # case above we did not foresee this one: keep the traceback.
        logger.exception("Unexpected error while loading %s", path.name)
        reason = f"{path.name}: unexpected {type(exc).__name__}"
        return FailedFile(source=path.name, reason=reason)


async def ingest_directory(
    directory: Path,
    *,
    embedder: Embedder,
    store: VectorStore,
    chunk_size: int,
    chunk_overlap: int,
) -> IngestReport:
    """Load every supported file, skipping and reporting the broken ones.

    If a file fails, chunks from its previous successful load stay in the store.
    Embedding and store errors are not caught: they would fail for every file.
    """
    supported, unsupported = list_files(directory)
    await store.ensure_collection()
    report = IngestReport(unsupported=[path.name for path in unsupported])
    for path in supported:
        # Parsing and embedding are CPU-bound: keep the event loop free.
        document = await asyncio.to_thread(_load, path)
        if isinstance(document, FailedFile):
            report.failed.append(document)
            continue
        chunks = chunk_document(document, size=chunk_size, overlap=chunk_overlap)
        vectors = await asyncio.to_thread(
            embedder.embed_documents, [c.text for c in chunks]
        )
        await store.replace_source(document.source, chunks, vectors)
        report.documents += 1
        report.chunks += len(chunks)
    return report
