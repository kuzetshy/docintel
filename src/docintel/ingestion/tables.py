"""Turn tables into lines of text, one per row.

Each row becomes a self-contained line, "Plan: Pro; Price: 20; Users: 5", so it
keeps its meaning when the chunker separates it from the header row.
"""

import re
from collections.abc import Sequence

Row = Sequence[str | None]

_YEAR_RE = re.compile(r"(FY ?)?(19|20)\d\d")
# In a two-column table "Name | Acme" cannot be told apart from a header, and
# its rows are clear without one.
_MIN_COLUMNS_FOR_HEADER = 3


def _clean(cell: str | None) -> str:
    return " ".join((cell or "").split())


def _is_header(row: list[str]) -> bool:
    """Guess whether the first row holds column names rather than data.

    Names are present in every column (the top-left corner may be empty) and
    contain no digits, except years: "2023" is a common column name.
    """
    if len(row) < _MIN_COLUMNS_FOR_HEADER or not all(row[1:]):
        return False
    return not any(
        re.search(r"\d", cell) and not _YEAR_RE.fullmatch(cell) for cell in row
    )


def _labelled(header: list[str], row: list[str]) -> str:
    # Rows may be shorter or longer than the header in malformed tables.
    names = header + [""] * (len(row) - len(header))
    return "; ".join(
        f"{name}: {cell}" if name else cell
        for name, cell in zip(names, row, strict=False)
        if cell
    )


def _clean_rows(table: Sequence[Row]) -> list[list[str]]:
    return [cleaned for row in table if any(cleaned := [_clean(c) for c in row])]


def find_header(table: Sequence[Row]) -> list[str] | None:
    """The column names, if the first row looks like a header."""
    rows = _clean_rows(table)
    return rows[0] if len(rows) > 1 and _is_header(rows[0]) else None


def table_lines(table: Sequence[Row], header: list[str] | None = None) -> list[str]:
    """One line per data row.

    Pass `header` for a table continued from another page; otherwise it is
    looked for in the table itself.
    """
    header = header or find_header(table)
    rows = _clean_rows(table)
    if header is None:
        return [" | ".join(cell for cell in row if cell) for row in rows]
    # A long table may repeat its header on every page.
    return [_labelled(header, row) for row in rows if row != header]
