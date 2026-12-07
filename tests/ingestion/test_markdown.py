from docintel.ingestion.markdown import parse_blocks, parse_title
from docintel.ingestion.models import Block


def test_blocks_carry_the_nearest_section() -> None:
    text = "# Title\n\npreface\n\n## One\n\nfirst\n  second  \n\n## Two\nthird"

    assert parse_blocks(text) == (
        Block(text="preface", section=None),
        Block(text="first", section="One"),
        Block(text="second", section="One"),
        Block(text="third", section="Two"),
    )


def test_text_without_content_gives_no_blocks() -> None:
    assert parse_blocks("# Title\n\n## Empty section\n\n") == ()


def test_title_is_the_first_top_level_heading() -> None:
    assert parse_title("intro\n# First\n# Second") == "First"
    assert parse_title("## Only a section") is None
