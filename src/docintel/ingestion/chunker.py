"""Block-based chunking that respects document sections.

Rules, in order:
1. A chunk never crosses a section boundary, so every chunk belongs to exactly
   one section (for legal texts: one article).
2. Blocks are packed into a chunk until adding the next one would exceed
   `size` characters.
3. The next chunk starts with the last blocks of the previous one, up to
   `overlap` characters, so a sentence cut at a boundary keeps its context.
4. A single block longer than `size` is split on word boundaries.

Parsing file formats into blocks happens before this step (see `loader.py`).
"""

import uuid
from itertools import groupby

from docintel.ingestion.models import Block, Chunk, Document

# Fixed namespace: the same source, content and index always give the same id.
_CHUNK_NAMESPACE = uuid.UUID("6f1c2b1e-6b8f-4b55-9a51-3d3f6c1f0a10")


def _split_long_line(line: str, size: int) -> list[str]:
    pieces: list[str] = []
    current = ""
    for word in line.split(" "):
        candidate = f"{current} {word}".strip()
        if len(candidate) > size and current:
            pieces.append(current)
            current = word
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def _joined_length(blocks: list[Block]) -> int:
    return len("\n".join(b.text for b in blocks))


def _pack(blocks: list[Block], size: int, overlap: int) -> list[list[Block]]:
    """Group blocks into chunks of at most `size` characters with overlap."""
    units: list[Block] = []
    for block in blocks:
        if len(block.text) > size:
            units.extend(
                block.model_copy(update={"text": piece})
                for piece in _split_long_line(block.text, size)
            )
        else:
            units.append(block)

    chunks: list[list[Block]] = []
    current: list[Block] = []
    for unit in units:
        if current and _joined_length([*current, unit]) > size:
            chunks.append(current)
            # Carry trailing blocks over as overlap, if they leave room.
            carried: list[Block] = []
            for previous in reversed(current):
                if _joined_length([previous, *carried, unit]) > size:
                    break
                if _joined_length([previous, *carried]) > overlap:
                    break
                carried.insert(0, previous)
            current = carried
        current.append(unit)
    if current:
        chunks.append(current)
    return chunks


def _chunk_id(document: Document, index: int) -> str:
    # `source` is part of the key: two files with identical content must not
    # share ids, or one would overwrite the other in the vector store.
    key = f"{document.source}:{document.id}:{index}"
    return str(uuid.uuid5(_CHUNK_NAMESPACE, key))


def chunk_document(
    document: Document, size: int = 800, overlap: int = 120
) -> list[Chunk]:
    if overlap >= size:
        raise ValueError("overlap must be smaller than size")

    chunks: list[Chunk] = []
    for section, blocks in groupby(document.blocks, key=lambda b: b.section):
        for packed in _pack(list(blocks), size, overlap):
            index = len(chunks)
            chunks.append(
                Chunk(
                    id=_chunk_id(document, index),
                    document_id=document.id,
                    title=document.title,
                    source=document.source,
                    section=section,
                    page_start=packed[0].page,
                    page_end=packed[-1].page,
                    index=index,
                    text="\n".join(b.text for b in packed),
                )
            )
    return chunks
