"""CLI: `python -m docintel.ingestion <directory>`."""

import argparse
import asyncio
import sys
from pathlib import Path

from docintel.config import get_settings
from docintel.ingestion.pipeline import IngestReport, ingest_directory
from docintel.llm import create_embedder
from docintel.retrieval.store import VectorStore, create_qdrant_client


def print_report(report: IngestReport, total_chunks: int) -> None:
    print(
        f"Ingested {report.documents} documents, {report.chunks} chunks; "
        f"collection now holds {total_chunks} chunks."
    )
    if report.unsupported:
        print(f"Unsupported, skipped: {', '.join(report.unsupported)}")
    if report.failed:
        print(f"Failed: {len(report.failed)}", file=sys.stderr)
        for failure in report.failed:
            print(f"  {failure.reason}", file=sys.stderr)


async def _run(directory: Path) -> IngestReport:
    settings = get_settings()
    embedder = create_embedder(settings)
    store = VectorStore(
        create_qdrant_client(settings.qdrant_url),
        settings.qdrant_collection,
        embedder.dimension,
    )
    report = await ingest_directory(
        directory,
        embedder=embedder,
        store=store,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    print_report(report, await store.count())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Load documents into Qdrant.")
    parser.add_argument("directory", type=Path)
    report = asyncio.run(_run(parser.parse_args().directory))
    return 1 if report.failed else 0  # non-zero exit code: scripts and CI notice


if __name__ == "__main__":
    sys.exit(main())
