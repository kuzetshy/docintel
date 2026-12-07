import logging
from pathlib import Path

import pytest

from docintel.ingestion import __main__ as cli
from docintel.ingestion import loader
from docintel.ingestion.models import Block
from docintel.ingestion.pipeline import FailedFile, IngestReport, ingest_directory
from docintel.llm.fake import FakeEmbedder
from docintel.retrieval.store import VectorStore

pytestmark = pytest.mark.anyio


async def ingest(directory: Path, store: VectorStore) -> IngestReport:
    return await ingest_directory(
        directory,
        embedder=FakeEmbedder(),
        store=store,
        chunk_size=800,
        chunk_overlap=120,
    )


async def test_broken_file_does_not_stop_the_others(
    tmp_path: Path, store: VectorStore
) -> None:
    (tmp_path / "a.md").write_text("first", encoding="utf-8")
    (tmp_path / "b.pdf").write_bytes(b"not a pdf")
    (tmp_path / "c.md").write_text("second", encoding="utf-8")
    (tmp_path / "d.xlsx").touch()

    report = await ingest(tmp_path, store)

    assert report == IngestReport(
        documents=2,
        chunks=2,
        failed=[
            FailedFile(
                source="b.pdf", reason="b.pdf: damaged or password-protected PDF"
            )
        ],
        unsupported=["d.xlsx"],
    )
    assert await store.count() == 2


async def test_unexpected_parser_error_is_reported_and_logged(
    tmp_path: Path,
    store: VectorStore,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def crash(path: Path) -> tuple[str | None, tuple[Block, ...]]:
        raise RecursionError("library bug")

    monkeypatch.setitem(loader.PARSERS, ".md", crash)
    (tmp_path / "a.md").touch()
    (tmp_path / "b.txt").write_text("fine", encoding="utf-8")

    with caplog.at_level(logging.ERROR):
        report = await ingest(tmp_path, store)

    assert report.documents == 1
    assert [f.reason for f in report.failed] == ["a.md: unexpected RecursionError"]
    assert "library bug" in caplog.text  # the traceback is kept


async def test_failed_file_keeps_its_previous_chunks(
    tmp_path: Path, store: VectorStore
) -> None:
    path = tmp_path / "a.txt"
    path.write_text("good version", encoding="utf-8")
    await ingest(tmp_path, store)

    path.write_bytes(b"\xff\xfe broken")
    report = await ingest(tmp_path, store)

    assert len(report.failed) == 1
    assert await store.count() == 1


async def test_embedding_error_stops_ingestion(
    tmp_path: Path, store: VectorStore
) -> None:
    class BrokenEmbedder(FakeEmbedder):
        def embed_documents(self, texts: object) -> list[list[float]]:
            raise RuntimeError("model is down")

    (tmp_path / "a.md").write_text("text", encoding="utf-8")

    with pytest.raises(RuntimeError, match="model is down"):
        await ingest_directory(
            tmp_path,
            embedder=BrokenEmbedder(),
            store=store,
            chunk_size=800,
            chunk_overlap=120,
        )


@pytest.mark.parametrize(
    ("failed", "code"), [([], 0), ([FailedFile(source="x", reason="x: bad")], 1)]
)
def test_cli_exit_code(
    failed: list[FailedFile], code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_run(directory: Path) -> IngestReport:
        return IngestReport(failed=failed)

    monkeypatch.setattr(cli, "_run", fake_run)
    monkeypatch.setattr("sys.argv", ["ingestion", "some/dir"])

    assert cli.main() == code


def test_cli_prints_problems(capsys: pytest.CaptureFixture[str]) -> None:
    report = IngestReport(
        documents=1,
        chunks=3,
        failed=[FailedFile(source="b.pdf", reason="b.pdf: damaged")],
        unsupported=["d.xlsx"],
    )

    cli.print_report(report, total_chunks=3)

    captured = capsys.readouterr()
    assert "Ingested 1 documents, 3 chunks" in captured.out
    assert "d.xlsx" in captured.out
    assert "b.pdf: damaged" in captured.err
