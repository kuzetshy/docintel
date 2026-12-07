"""The week 2 goal: 20 documents of different formats load without errors."""

import shutil
from pathlib import Path

import pytest

from docintel.ingestion.loader import list_files, load_document
from docintel.ingestion.pipeline import ingest_directory
from docintel.llm.fake import FakeEmbedder
from docintel.retrieval.store import VectorStore

SAMPLES = Path(__file__).parents[2] / "data" / "samples"

needs_tesseract = pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="Tesseract is not installed"
)

# One fact per document, as it must appear after parsing: (file, page, text).
FACTS = [
    ("eu-ai-act.md", None, "The following AI practices shall be prohibited"),
    ("gdpr.md", None, "processed lawfully, fairly and in a transparent manner"),
    ("faq-support.md", None, "refund within 14 days"),
    ("meeting-notes.txt", None, "from May to September 2026"),
    ("nist-ai-rmf.pdf", 17, "For AI systems to be trustworthy"),
    ("invoice-ls-2026-001.pdf", 1, "Quantity: 10; Unit price (EUR): 120.00"),
    ("invoice-ls-2026-002.pdf", 1, "Description: Support hours; Quantity: 16"),
    ("invoice-ls-2026-003.pdf", 1, "EUR 3,546.20"),
    # the table continues on page 2 and keeps its column names
    ("invoice-ls-2026-004.pdf", 2, "Description: Sensor kit type 40; Quantity: 1"),
    ("lumora-annual-report-2024.pdf", 4, "Revenue; 2023: 41.2; 2024: 48.6"),
    ("lumora-annual-report-2025.pdf", 4, "Revenue; 2024: 48.6; 2025: 55.9"),
    ("contract-harbor-foods.docx", None, "Priority: Critical; Response time: 1 hour"),
    ("contract-nordwind-nda.docx", None, "penalty of EUR 50,000"),
    ("contract-office-lease.docx", None, "Item: Heating; Monthly cost (EUR): 1,150"),
    ("policy-information-security.docx", None, "Class: Restricted; Example: Payroll"),
    ("policy-leave.docx", None, "28 days of paid annual leave"),
]
SCANNED_FACTS = [
    ("acceptance-protocol-mixed.pdf", 2, "passed on 22 May 2026"),
    ("invoice-ls-2025-117-scan.pdf", 1, "EUR 1,190.00"),
    ("invoice-ls-2025-118-scan.pdf", 1, "EUR 6,783.00"),
    ("letter-termination-scan.pdf", 1, "closure of our Edinburgh branch"),
]


def assert_fact(name: str, page: int | None, text: str) -> None:
    blocks = load_document(SAMPLES / name).blocks
    assert any(b.page == page and text in b.text for b in blocks)


def test_every_sample_has_a_fact() -> None:
    supported, unsupported = list_files(SAMPLES)

    assert [p.name for p in supported] == sorted(
        name for name, _, _ in FACTS + SCANNED_FACTS
    )
    assert unsupported == []


@pytest.mark.parametrize(("name", "page", "text"), FACTS)
def test_sample_is_parsed(name: str, page: int | None, text: str) -> None:
    assert_fact(name, page, text)


@needs_tesseract
@pytest.mark.parametrize(("name", "page", "text"), SCANNED_FACTS)
def test_scanned_sample_is_parsed(name: str, page: int | None, text: str) -> None:
    assert_fact(name, page, text)


@needs_tesseract
@pytest.mark.anyio
async def test_all_samples_load_without_errors(store: VectorStore) -> None:
    report = await ingest_directory(
        SAMPLES,
        embedder=FakeEmbedder(),
        store=store,
        chunk_size=800,
        chunk_overlap=120,
    )

    assert report.failed == []
    assert report.documents == 20
    assert await store.count() == report.chunks
