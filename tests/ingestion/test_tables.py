import pytest

from docintel.ingestion.tables import Row, table_lines


def test_rows_are_labelled_with_column_names() -> None:
    table = [["Plan", "Price", "Users"], ["Basic", "10", "1"], ["Pro", "20", "5"]]

    assert table_lines(table) == [
        "Plan: Basic; Price: 10; Users: 1",
        "Plan: Pro; Price: 20; Users: 5",
    ]


def test_years_are_column_names_and_corner_may_be_empty() -> None:
    table = [["", "2023", "FY 2024"], ["Revenue", "100", "120"]]

    assert table_lines(table) == ["Revenue; 2023: 100; FY 2024: 120"]


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        # two columns: a form, not a header with data
        ([["Name", "Acme"], ["Invoice", "42"]], ["Name | Acme", "Invoice | 42"]),
        # digits in the first row: data (a table continued from another page)
        ([["Pro", "20", "5"], ["Max", "90", "9"]], ["Pro | 20 | 5", "Max | 90 | 9"]),
        # a title merged across the first row
        ([["Prices", "", ""], ["Pro", "x", "y"]], ["Prices", "Pro | x | y"]),
        # a lone row must not be mistaken for a header and lost
        ([["Plan", "Price", "Users"]], ["Plan | Price | Users"]),
        ([], []),
    ],
)
def test_tables_without_header(table: list[Row], expected: list[str]) -> None:
    assert table_lines(table) == expected


def test_messy_cells() -> None:
    table: list[Row] = [
        ["Plan", "Price\n(EUR)", "Users"],
        [None, " ", ""],
        ["Pro", None, " 5 \n seats "],
        ["Max", "90", "9", "extra"],
        ["Plan", "Price (EUR)", "Users"],
    ]

    assert table_lines(table) == [
        "Plan: Pro; Users: 5 seats",
        "Plan: Max; Price (EUR): 90; Users: 9; extra",
    ]
