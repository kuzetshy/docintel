# DocIntel

Portfolio project 
A document intelligence platform: RAG with citations, structured extraction,
a LangGraph agent, automated evaluation and tracing.

Full plan: docs/plan.md (local only, git-ignored). Read it before starting
any task. The public summary of the plan lives in README.

## Stack
Python 3.12, uv, FastAPI, Pydantic, LangChain / LangGraph / LlamaIndex,
Qdrant (or pgvector), PostgreSQL, Langfuse, Docker Compose, GitHub Actions,
pytest, ruff, mypy.

## Rules
- Type hints everywhere. Code must pass `ruff` and `mypy`.
- All LLM calls go through `src/docintel/llm`. No direct provider SDK calls elsewhere.
- Secrets live only in `.env` (git-ignored). Never hardcode or commit keys.
- Every feature ships with tests. Build a thin vertical slice first, then widen.
- Quality metrics are computed in `eval/` and recorded in README.
- Small commits, conventional commit messages (feat:, fix:, chore:, docs:, test:).
- Before large changes, show a short plan and wait for confirmation.
- Use only open or synthetic data. No real personal data.
- Prefer cheap models during development to limit API cost.
- At the end of every session, append a study section to `docs/study.md`
  (local only, git-ignored; in Russian): what we built and why, key concepts to read up on, links to
  official docs, and likely interview questions with short answers.

## Commands
- Install: `uv sync`
- Git hooks (once after clone): `uv run pre-commit install`
- Run API: `uv run uvicorn docintel.api.main:app --reload`
- Tests: `uv run pytest` (offline; live provider tests: `uv run pytest -m live`)
- Lint/types: `uv run ruff check . && uv run mypy src`
- Stack (api, postgres, qdrant): `docker compose up -d`
- Stack + Langfuse: `docker compose --profile observability up -d`
- Ingest samples: `docker compose exec api python -m docintel.ingestion /app/data/samples`
  (locally: `uv run python -m docintel.ingestion data/samples`)

## Current stage (update after every changes!)
Weeks 1 and 2 done. Week 1: `docker compose up` + ingest gives working Q&A with citations.
Done: repo skeleton, ruff/mypy strict/pytest, pre-commit gitleaks, CI
(quality, docker smoke test, secrets), Dockerfile + Compose (api, postgres,
qdrant; Langfuse v4 stack under the `observability` profile), LLM layer
(`src/docintel/llm`: ChatModel/Embedder protocols, Gemini adapter on
gemini-3.5-flash-lite free tier, local fastembed bge-small, fakes, retries,
timeouts, cost), settings in `src/docintel/config.py`, thin RAG slice:
Markdown loader + section-aware chunker (`ingestion/`), Qdrant store with
idempotent re-ingest (`retrieval/store.py`), RagService with score threshold
0.6 + NOT_FOUND marker and [n] citations (`rag/`), POST /ask. Sample data:
GDPR Art. 5, 6, 17 and AI Act Art. 5 in `data/samples/`.
Ruff TID251 bans provider SDK and qdrant_client imports outside their module.
Week 2: step 1 done: every format parses into `Block`s
(`ingestion/models.py`, Markdown in `ingestion/markdown.py`), the chunker works
on blocks only, chunk ids include the source. Step 2 done: text PDFs via
pdfplumber (`ingestion/pdf.py`), page_start/page_end in chunks and citations;
scans and damaged files raise DocumentLoadError. Step 3 done: DOCX via
python-docx (`ingestion/docx.py`), section = heading path, parsers registered in
`loader.PARSERS`. Step 4 done: tables (`ingestion/tables.py`), one line per row
labelled with column names; in PDF only ruled tables. Step 5 done:
broken files are skipped and listed in IngestReport, CLI exits 1. Step 6
done: scanned PDF pages go through Tesseract (`ingestion/ocr.py`; system package,
installed in Dockerfile and CI, locally `brew install tesseract`). Step 7 done:
20 documents in `data/samples` (origins in `data/README.md`, synthetic ones from
`scripts/generate_samples.py`), one checked fact per file in
`tests/ingestion/test_samples.py`.
Week 2 done: 20 documents (MD, TXT, PDF, scans, DOCX) load without errors.
README.md written (update its roadmap and limitations with each feature).
Known issues: a chunk from a short PDF may span many pages, so its
page range is wide; very bad scans are indexed as garbage without an error.
Next (week 3): hybrid search (vector + BM25), reranking, better citations, refusal.
