"""Data types produced by ingestion."""

from pydantic import BaseModel, ConfigDict, Field


class Block(BaseModel):
    """One paragraph or line of a document, in reading order.

    Every file format is parsed into blocks, so the chunker does not need to
    know which format a document came from.
    """

    model_config = ConfigDict(frozen=True)

    text: str = Field(min_length=1)
    section: str | None = Field(default=None, description="Heading it belongs to.")
    page: int | None = Field(
        default=None, ge=1, description="Page number, for formats that have pages."
    )


class Document(BaseModel):
    """A loaded source document."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(description="SHA-256 of the content: same content, same id.")
    title: str
    source: str = Field(description="Where the document came from (file name).")
    blocks: tuple[Block, ...]


class Chunk(BaseModel):
    """A piece of a document small enough to embed and to quote."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(description="UUID derived from source, document id and index.")
    document_id: str
    title: str
    source: str
    section: str | None = Field(description="Heading the chunk belongs to, if any.")
    # A chunk may start on one page and end on the next.
    page_start: int | None = None
    page_end: int | None = None
    index: int = Field(ge=0)
    text: str
