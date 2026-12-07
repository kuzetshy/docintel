import shutil
import subprocess
from pathlib import Path

import pdfplumber
import pytest
from fpdf import FPDF
from PIL import Image

from docintel.ingestion import ocr
from docintel.ingestion.errors import DocumentLoadError, OcrError
from docintel.ingestion.loader import load_document
from docintel.ingestion.pdf import parse_pdf

needs_tesseract = pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="Tesseract is not installed"
)

IMAGE = Image.new("RGB", (50, 50), "white")


def make_scan(path: Path, pages: list[str], stamp: str = "") -> Path:
    """A PDF whose pages are pictures of text, optionally with a real text stamp."""
    source = FPDF()
    source.set_font("Helvetica", size=14)
    for text in pages:
        source.add_page()
        source.multi_cell(w=0, text=text)
    source_path = path.with_suffix(".source.pdf")
    source.output(str(source_path))

    scan = FPDF()
    scan.set_font("Helvetica", size=10)
    with pdfplumber.open(source_path) as pdf:
        for page in pdf.pages:
            scan.add_page()
            scan.image(page.to_image(resolution=200).original, x=0, y=0, w=scan.w)
            if stamp:
                scan.text(10, 290, stamp)
    scan.output(str(path))
    return path


def fake_ocr(monkeypatch: pytest.MonkeyPatch, lines: list[str]) -> list[Image.Image]:
    """Replace OCR with a fixed answer; returns the images it was called with."""
    calls: list[Image.Image] = []

    def recognize(image: Image.Image) -> list[str]:
        calls.append(image)
        return lines

    monkeypatch.setattr(ocr, "recognize", recognize)
    return calls


@needs_tesseract
def test_scanned_pages_are_recognized(tmp_path: Path) -> None:
    path = make_scan(
        tmp_path / "scan.pdf",
        ["Personal data shall be processed lawfully.", "The fine is 20000 EUR."],
    )

    _, blocks = parse_pdf(path)

    assert [(b.page, b.text) for b in blocks] == [
        (1, "Personal data shall be processed lawfully."),
        (2, "The fine is 20000 EUR."),
    ]


def test_stamped_page_number_does_not_hide_a_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = fake_ocr(monkeypatch, ["recognized"])
    path = make_scan(tmp_path / "scan.pdf", ["text"], stamp="Page 1")

    _, blocks = parse_pdf(path)

    assert [b.text for b in blocks] == ["recognized"]
    assert len(calls) == 1


def test_page_with_text_and_picture_is_not_recognized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = fake_ocr(monkeypatch, ["should not be used"])
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    pdf.add_page()
    pdf.cell(text="An ordinary page with a company logo.")
    pdf.image(IMAGE, x=10, y=50, w=20)
    path = tmp_path / "a.pdf"
    pdf.output(str(path))

    _, blocks = parse_pdf(path)

    assert [b.text for b in blocks] == ["An ordinary page with a company logo."]
    assert calls == []


def test_huge_page_is_rendered_at_lower_resolution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = fake_ocr(monkeypatch, ["poster"])
    pdf = FPDF(unit="in", format=(50, 100))
    pdf.add_page()
    pdf.image(IMAGE, x=0, y=0, w=50)
    path = tmp_path / "a.pdf"
    pdf.output(str(path))

    parse_pdf(path)

    assert max(calls[0].size) <= 5001


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (FileNotFoundError(), "Tesseract is not installed"),
        (subprocess.TimeoutExpired("tesseract", 60), "longer than 60 s"),
        (
            subprocess.CalledProcessError(1, "tesseract", stderr=b"no language"),
            "OCR failed: no language",
        ),
    ],
)
def test_tesseract_problems_become_ocr_errors(
    monkeypatch: pytest.MonkeyPatch, error: Exception, message: str
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(subprocess, "run", fail)

    with pytest.raises(OcrError, match=message):
        ocr.recognize(IMAGE)


def test_ocr_error_names_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(image: Image.Image) -> list[str]:
        raise OcrError("broken")

    monkeypatch.setattr(ocr, "recognize", fail)
    path = make_scan(tmp_path / "scan.pdf", ["text"])

    with pytest.raises(DocumentLoadError, match=r"scan\.pdf: broken"):
        load_document(path)
