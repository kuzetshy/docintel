from pathlib import Path

import pytest
from fpdf import FPDF

from docintel.ingestion.chunker import chunk_document
from docintel.ingestion.errors import DocumentLoadError
from docintel.ingestion.loader import load_directory, load_document
from docintel.ingestion.pdf import parse_pdf


def make_pdf(
    path: Path,
    pages: list[list[str]],
    *,
    title: str | None = None,
    password: str | None = None,
) -> Path:
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    if title:
        pdf.set_title(title)
    for lines in pages:
        pdf.add_page()
        for line in lines:
            pdf.cell(text=line, new_x="LMARGIN", new_y="NEXT")
    if password:
        pdf.set_encryption(owner_password="owner", user_password=password)
    pdf.output(str(path))
    return path


def test_blocks_carry_page_numbers(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "a.pdf", [["first page"], ["second page", "more"]])

    _, blocks = parse_pdf(path)

    assert [(b.text, b.page) for b in blocks] == [
        ("first page", 1),
        ("second page", 2),
        ("more", 2),
    ]


def test_blank_page_keeps_page_numbering(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "a.pdf", [["one"], [], ["three"]])

    _, blocks = parse_pdf(path)

    assert [(b.text, b.page) for b in blocks] == [("one", 1), ("three", 3)]


def test_repeated_headers_and_footers_are_removed(tmp_path: Path) -> None:
    bodies = ["alpha", "beta", "gamma", "delta"]
    pages = [["ACME Report", body, f"Page {i}"] for i, body in enumerate(bodies, 1)]
    path = make_pdf(tmp_path / "a.pdf", pages)

    _, blocks = parse_pdf(path)

    assert [b.text for b in blocks] == bodies


def test_rotated_text_is_dropped(tmp_path: Path) -> None:
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    pdf.add_page()
    pdf.cell(text="normal text")
    with pdf.rotation(90, x=100, y=150):
        pdf.text(100, 150, "sideways")
    path = tmp_path / "a.pdf"
    pdf.output(str(path))

    _, blocks = parse_pdf(path)

    assert [b.text for b in blocks] == ["normal text"]


def test_tightly_set_words_stay_separate(tmp_path: Path) -> None:
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    pdf.add_page()
    x = 20.0
    for word in ["risk", "management", "framework"]:
        pdf.text(x, 20, word)
        # 2.5pt gap (FPDF units are mm): below pdfplumber's default of 3pt.
        x += pdf.get_string_width(word) + 2.5 / pdf.k
    path = tmp_path / "a.pdf"
    pdf.output(str(path))

    _, blocks = parse_pdf(path)

    assert [b.text for b in blocks] == ["risk management framework"]


def add_table(pdf: FPDF, rows: list[list[str]]) -> None:
    with pdf.table(first_row_as_headings=False) as table:
        for cells in rows:
            row = table.row()
            for cell in cells:
                row.cell(cell)


def test_table_rows_keep_position_and_are_read_once(tmp_path: Path) -> None:
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    pdf.add_page()
    pdf.cell(text="before", new_x="LMARGIN", new_y="NEXT")
    add_table(
        pdf, [["Plan", "Price", "Users"], ["Basic", "10", "1"], ["Pro", "20", "5"]]
    )
    pdf.cell(text="after", new_x="LMARGIN", new_y="NEXT")
    path = tmp_path / "a.pdf"
    pdf.output(str(path))

    _, blocks = parse_pdf(path)

    assert [b.text for b in blocks] == [
        "before",
        "Plan: Basic; Price: 10; Users: 1",
        "Plan: Pro; Price: 20; Users: 5",
        "after",
    ]


def test_similar_table_rows_are_not_taken_for_headers(tmp_path: Path) -> None:
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    for number in range(1, 5):
        pdf.add_page()
        add_table(pdf, [[f"Item {number}", "10"], [f"Total {number}", "20"]])
    path = tmp_path / "a.pdf"
    pdf.output(str(path))

    _, blocks = parse_pdf(path)

    assert len(blocks) == 8


def test_table_continued_on_next_page_keeps_column_names(tmp_path: Path) -> None:
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    pdf.add_page()
    add_table(pdf, [["Plan", "Price", "Users"], ["Basic", "10", "1"]])
    pdf.add_page()  # the first row has no digits, so it looks like a header
    add_table(pdf, [["Free", "none", "one"], ["Pro", "20", "5"]])
    pdf.add_page()
    pdf.cell(text="Another table", new_x="LMARGIN", new_y="NEXT")
    add_table(pdf, [["x", "1", "2"], ["y", "3", "4"]])
    path = tmp_path / "a.pdf"
    pdf.output(str(path))

    _, blocks = parse_pdf(path)

    assert [(b.page, b.text) for b in blocks] == [
        (1, "Plan: Basic; Price: 10; Users: 1"),
        (2, "Plan: Free; Price: none; Users: one"),
        (2, "Plan: Pro; Price: 20; Users: 5"),
        (3, "Another table"),
        (3, "x | 1 | 2"),
        (3, "y | 3 | 4"),
    ]


def test_framed_text_is_not_a_table(tmp_path: Path) -> None:
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    pdf.add_page()
    pdf.cell(text="boxed note", border=1)
    path = tmp_path / "a.pdf"
    pdf.output(str(path))

    _, blocks = parse_pdf(path)

    assert [b.text for b in blocks] == ["boxed note"]


def test_title_comes_from_metadata_or_file_name(tmp_path: Path) -> None:
    titled = make_pdf(tmp_path / "a.pdf", [["x"]], title="Annual Report")
    untitled = make_pdf(tmp_path / "b.pdf", [["x"]])

    assert load_document(titled).title == "Annual Report"
    assert load_document(untitled).title == "b"


def test_chunk_records_the_pages_it_spans(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "a.pdf", [["end of one"], ["start of two"]])

    (chunk,) = chunk_document(load_document(path))

    assert (chunk.page_start, chunk.page_end) == (1, 2)


def test_pdf_without_text_is_an_error(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "scan.pdf", [[]])

    with pytest.raises(DocumentLoadError, match=r"scan\.pdf: no text layer"):
        load_document(path)


def test_damaged_pdf_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"this is not a pdf")

    with pytest.raises(DocumentLoadError, match=r"bad\.pdf: damaged"):
        load_document(path)


def test_password_protected_pdf_is_an_error(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "locked.pdf", [["secret"]], password="pw")

    with pytest.raises(DocumentLoadError, match=r"locked\.pdf: damaged or password"):
        load_document(path)


def test_load_directory_accepts_uppercase_extension(tmp_path: Path) -> None:
    make_pdf(tmp_path / "A.PDF", [["text"]])

    assert [d.source for d in load_directory(tmp_path)] == ["A.PDF"]
