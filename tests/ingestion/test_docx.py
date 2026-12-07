from pathlib import Path
from zipfile import ZipFile

import docx
import pytest
from docx.document import Document as WordDocument
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from docintel.ingestion.docx import parse_docx
from docintel.ingestion.errors import DocumentLoadError
from docintel.ingestion.loader import load_directory, load_document


def save(document: WordDocument, path: Path) -> Path:
    document.save(str(path))
    return path


def add_xml(document: WordDocument, xml: str) -> None:
    """Append raw WordprocessingML, for features python-docx cannot write."""
    wrapped = parse_xml(f"<w:body {nsdecls('w')}>{xml}</w:body>")
    for child in list(wrapped):
        document.element.body.insert_element_before(child, "w:sectPr")


def test_section_is_the_path_of_headings(tmp_path: Path) -> None:
    d = docx.Document()
    d.add_paragraph("preface")
    d.add_heading("Terms", level=1)
    d.add_paragraph("general")
    d.add_heading("Payment", level=2)
    d.add_paragraph("30 days")
    d.add_heading("Delivery", level=2)
    d.add_paragraph("by mail")
    d.add_heading("Annex", level=1)
    d.add_paragraph("extra")

    _, blocks = parse_docx(save(d, tmp_path / "a.docx"))

    assert [(b.section, b.text) for b in blocks] == [
        (None, "preface"),
        ("Terms", "general"),
        ("Terms > Payment", "30 days"),
        ("Terms > Delivery", "by mail"),
        ("Annex", "extra"),
    ]
    assert all(b.page is None for b in blocks)


def test_custom_style_based_on_heading_is_a_heading(tmp_path: Path) -> None:
    d = docx.Document()
    style = d.styles.add_style("Clause", WD_STYLE_TYPE.PARAGRAPH)
    style.base_style = d.styles["Heading 1"]
    d.add_paragraph("Liability", style="Clause")
    d.add_paragraph("body")

    _, blocks = parse_docx(save(d, tmp_path / "a.docx"))

    assert [(b.section, b.text) for b in blocks] == [("Liability", "body")]


@pytest.mark.parametrize(
    ("visible", "metadata", "expected"),
    [
        ("Contract", "Old draft", "Contract"),
        (None, "From metadata", "From metadata"),
        (None, "", "a"),
        (None, "Word Document", "a"),  # python-docx placeholder
    ],
)
def test_title_sources(
    tmp_path: Path, visible: str | None, metadata: str, expected: str
) -> None:
    d = docx.Document()
    d.core_properties.title = metadata
    if visible:
        d.add_heading(visible, level=0)  # level 0 is Word's "Title" style
    d.add_paragraph("body")

    document = load_document(save(d, tmp_path / "a.docx"))

    assert document.title == expected
    assert [b.text for b in document.blocks] == ["body"]


def test_tracked_changes_are_read_as_accepted(tmp_path: Path) -> None:
    d = docx.Document()
    add_xml(
        d,
        '<w:p><w:r><w:t xml:space="preserve">Fee is </w:t></w:r>'
        '<w:del w:id="1" w:author="x"><w:r><w:delText>100</w:delText></w:r></w:del>'
        '<w:ins w:id="2" w:author="x"><w:r><w:t>200</w:t></w:r></w:ins></w:p>'
        '<w:p><w:moveFrom w:id="3" w:author="x"><w:r><w:t>moved</w:t></w:r>'
        "</w:moveFrom></w:p>"
        '<w:p><w:moveTo w:id="4" w:author="x"><w:r><w:t>moved</w:t></w:r>'
        "</w:moveTo></w:p>",
    )

    _, blocks = parse_docx(save(d, tmp_path / "a.docx"))

    assert [b.text for b in blocks] == ["Fee is 200", "moved"]


def test_content_controls_are_read(tmp_path: Path) -> None:
    d = docx.Document()
    add_xml(
        d,
        "<w:sdt><w:sdtContent><w:p><w:r><w:t>block field</w:t></w:r></w:p>"
        "</w:sdtContent></w:sdt>"
        '<w:p><w:r><w:t xml:space="preserve">Name: </w:t></w:r><w:sdt><w:sdtContent>'
        "<w:r><w:t>inline field</w:t></w:r></w:sdtContent></w:sdt></w:p>",
    )

    _, blocks = parse_docx(save(d, tmp_path / "a.docx"))

    assert [b.text for b in blocks] == ["block field", "Name: inline field"]


def test_whitespace_is_normalised_and_empty_paragraphs_skipped(tmp_path: Path) -> None:
    d = docx.Document()
    d.add_paragraph("a\tb\nc   d")
    d.add_paragraph("   ")

    _, blocks = parse_docx(save(d, tmp_path / "a.docx"))

    assert [b.text for b in blocks] == ["a b c d"]


def test_table_of_contents_is_skipped(tmp_path: Path) -> None:
    d = docx.Document()
    d.styles.add_style("toc 1", WD_STYLE_TYPE.PARAGRAPH)
    d.add_paragraph("Contents", style="TOC Heading")
    d.add_paragraph("Terms 1", style="toc 1")
    d.add_heading("Terms", level=1)
    d.add_paragraph("body")

    _, blocks = parse_docx(save(d, tmp_path / "a.docx"))

    assert [(b.section, b.text) for b in blocks] == [("Terms", "body")]


def test_table_rows_keep_position_and_section(tmp_path: Path) -> None:
    d = docx.Document()
    d.add_heading("Prices", level=1)
    d.add_paragraph("before")
    table = d.add_table(rows=2, cols=3)
    for i, text in enumerate(["Plan", "Price", "Users", "Pro", "20", "5"]):
        table.cell(i // 3, i % 3).text = text
    d.add_paragraph("after")

    _, blocks = parse_docx(save(d, tmp_path / "a.docx"))

    assert [(b.section, b.text) for b in blocks] == [
        ("Prices", "before"),
        ("Prices", "Plan: Pro; Price: 20; Users: 5"),
        ("Prices", "after"),
    ]


def test_merged_cells(tmp_path: Path) -> None:
    d = docx.Document()
    table = d.add_table(rows=3, cols=3)
    for i, text in enumerate(["Team", "Name", "Role", "", "Ann", "dev", "", "", ""]):
        table.cell(i // 3, i % 3).text = text
    table.cell(1, 0).merge(table.cell(2, 0)).text = "Core"
    table.cell(2, 1).merge(table.cell(2, 2)).text = "vacant"

    _, blocks = parse_docx(save(d, tmp_path / "a.docx"))

    assert [b.text for b in blocks] == [
        "Team: Core; Name: Ann; Role: dev",
        "Team: Core; Name: vacant",
    ]


def test_document_without_text_is_an_error(tmp_path: Path) -> None:
    path = save(docx.Document(), tmp_path / "empty.docx")

    with pytest.raises(DocumentLoadError, match=r"empty\.docx: no text"):
        load_document(path)


@pytest.mark.parametrize("content", [b"", b"not a zip", b"PK\x03\x04 broken"])
def test_damaged_docx_is_an_error(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "bad.docx"
    path.write_bytes(content)

    with pytest.raises(DocumentLoadError, match=r"bad\.docx: damaged"):
        load_document(path)


def test_docx_with_broken_xml_is_an_error(tmp_path: Path) -> None:
    good = save(docx.Document(), tmp_path / "good.docx")
    path = tmp_path / "bad.docx"
    with ZipFile(good) as source, ZipFile(path, "w") as target:
        for name in source.namelist():
            broken = name == "word/document.xml"
            target.writestr(name, b"<w:document" if broken else source.read(name))

    with pytest.raises(DocumentLoadError, match=r"bad\.docx: damaged"):
        load_document(path)


def test_load_directory_skips_word_lock_files(tmp_path: Path) -> None:
    d = docx.Document()
    d.add_paragraph("body")
    save(d, tmp_path / "a.docx")
    (tmp_path / "~$a.docx").write_bytes(b"lock")

    assert [x.source for x in load_directory(tmp_path)] == ["a.docx"]
