# Architecture

```
Browser (React) --/api--> FastAPI routes --> Services --> FAISS files, SQLite, OpenAI API
```

**Ingestion:** download PDF → extract pages → clean → chunk → embed → FAISS index

**Chat:** question + last 4 exchanges → standalone search query (OpenAI) → embed → FAISS search →
score filter and paper balancing → prompt with numbered passages → OpenAI answer → citation
check → store in memory → response

| Layer | Path | Responsibility |
|---|---|---|
| Routes | `app/api` | HTTP only: validation, status codes, response mapping |
| Services | `app/services` | All behaviour, one folder per concern |
| Composition | `app/core/container.py` | Creates services and passes in their dependencies |
| Configuration | `app/core/config.py` | Typed settings from `.env` |

## Storage

| Data | Location |
|---|---|
| Original PDFs | `data/raw` |
| Extracted page text and counts | `data/processed` |
| Vectors, chunk records, manifest | `data/vector_store` |
| Memory, answer IDs, feedback | `data/app.db` (SQLite) |
| Evaluation runs | `evaluation/results` |

## Decisions

- **Exact search (`IndexFlatIP`).** With under 1,000 vectors, exact search is fast and has no
  recall loss. An approximate index would add tuning for no benefit.
- **One chunk, one page.** Chunks never cross pages, so every citation has a single page number.
  The cost is that a sentence crossing a page break is split.
- **All-or-nothing indexing.** If any paper fails, the previous index stays in use.
- **Checksums.** The manifest is written last and stores checksums, so an interrupted or damaged
  write is detected at startup and the index is rebuilt.
- **Session IDs are random UUIDs.** They isolate conversations but are not authentication.
