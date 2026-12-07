"""Parse Markdown and plain text into blocks."""

from pathlib import Path

from docintel.ingestion.models import Block


def parse_title(text: str) -> str | None:
    """The first `# ` heading, if any."""
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return None


def parse_blocks(text: str) -> tuple[Block, ...]:
    """One block per non-empty line, labelled with the nearest `## ` heading."""
    blocks: list[Block] = []
    section: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("## "):
            section = line[3:].strip()
        elif line.startswith("# "):
            continue  # document title, already stored on the Document
        else:
            blocks.append(Block(text=line, section=section))
    return tuple(blocks)


def parse_text_file(path: Path) -> tuple[str | None, tuple[Block, ...]]:
    text = path.read_text(encoding="utf-8")
    return parse_title(text), parse_blocks(text)
