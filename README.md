# DocIntel

[![CI](https://github.com/kuzetshy/docintel/actions/workflows/ci.yml/badge.svg)](https://github.com/kuzetshy/docintel/actions/workflows/ci.yml)

Ask questions about your documents and get answers with citations. DocIntel reads
PDF (including scans), Word, Markdown and text files, finds the relevant passages
and answers only from them. If the answer is not there, it says so.

Work in progress: question answering works today; see the [roadmap](#roadmap).

## Example

The answer below comes from a scanned letter, read with OCR:

```bash
curl -s localhost:8000/ask -H "Content-Type: application/json" \
  -d '{"question": "Why did Granite Peak Tours terminate its subscription?"}'
```

```json
{
  "answer": "Granite Peak Tours terminated its subscription due to the closure of their Edinburgh branch [1].",
  "found": true,
  "citations": [
    {
      "number": 1,
      "source": "letter-termination-scan.pdf",
      "page_start": 1,
      "score": 0.8286
    }
  ],
  "cost_usd": 0.0001698
}
```

Some fields are left out for brevity.

## How it works

```mermaid
flowchart LR
    subgraph Ingestion
        F[PDF, DOCX, MD, TXT] --> P[Parse<br>text, tables, OCR] --> C[Split into chunks] --> E[Embed]
    end
    E --> Q[(Qdrant)]
    subgraph "POST /ask"
        U[Question] --> V[Embed] --> S[Search]
        S -->|relevant chunks| L[LLM] --> A[Answer + citations]
        S -->|nothing relevant| N[Not found]
    end
    Q --> S
```

Design choices:

- **Two checks against made-up answers.** If no chunk is similar enough to the
  question, the LLM is not called at all. If it is called, it may still reply that
  the sources do not contain the answer.
- **One format for all files.** Every parser produces the same list of blocks, so
  adding a file type does not touch chunking or search.
- **Tables stay readable.** Each row becomes a line with its column names
  (`Plan: Pro; Price: 20`), so it makes sense even when cut off from the header.
- **A bad file does not stop the rest.** It is skipped and listed in the report.
- **Repeatable loading.** Loading a file again replaces its old version.
- **Swappable providers.** All LLM calls go through one module; a lint rule forbids
  importing provider SDKs elsewhere.

## Quickstart

You need Docker and a free Gemini API key from
[Google AI Studio](https://aistudio.google.com).

```bash
git clone https://github.com/kuzetshy/docintel.git
cd docintel
cp .env.example .env    # then set GEMINI_API_KEY and POSTGRES_PASSWORD

docker compose up -d --build
docker compose exec api python -m docintel.ingestion /app/data/samples
```

The first load downloads the embedding model. Then run the example above or open
the interactive API docs at <http://localhost:8000/docs>.

The repository includes [20 sample documents](data/README.md), public or synthetic.
To use your own, put them in a folder under `data/` and load that folder. Passages
sent to the LLM leave your machine; embeddings and OCR run locally.

## Development

Needs [uv](https://docs.astral.sh/uv/) and Tesseract (`brew install tesseract` or
`apt install tesseract-ocr`).

```bash
uv sync
uv run pre-commit install
uv run pytest                                # offline, no API key needed
uv run ruff check . && uv run mypy src
```

```
src/docintel/
  api/        FastAPI endpoints
  ingestion/  parsers, OCR, chunking
  retrieval/  Qdrant store
  rag/        prompt, answers, citations
  llm/        LLM and embedding providers
```

**Stack:** Python 3.12, FastAPI, Pydantic, Qdrant, Gemini, fastembed, pdfplumber,
Tesseract, Docker Compose, GitHub Actions.

## Roadmap

- [x] Question answering with citations
- [x] PDF, DOCX, tables, OCR
- [ ] Hybrid search (vector + BM25) and reranking
- [ ] Evaluation dataset, quality metrics, tracing with Langfuse
- [ ] Structured extraction: documents to validated JSON
- [ ] LangGraph agent with tools and human approval
- [ ] Authentication, PII masking, quality checks in CI
- [ ] Cloud deployment

## Limitations

- English only: so are the embedding model and OCR.
- Tables without ruled lines in PDF are read as plain text, and so are tables in scans.
- Very poor scans are indexed as garbage without a warning.
- Answer quality has not been measured yet.
- No authentication: run it locally only.
