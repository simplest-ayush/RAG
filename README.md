# Research Paper RAG Application

Ask questions about five NLP papers (Transformer, BERT, GPT-3, T5, RoBERTa) and get answers that
cite the paper and page. Built with FastAPI, FAISS, Sentence Transformers, the OpenAI API and React.

> **Difference from the assignment brief:** section 3 asks for an open-source LLM from Hugging Face
> or Ollama. This project uses the OpenAI API for generation. Embeddings (all-MiniLM-L6-v2) and
> vector search (FAISS) are open source and run locally.

## Setup

You need Python 3.12, Node.js 22 and an OpenAI API key. Commands are for PowerShell, run from the
project folder.

```powershell
# 1. Backend
python -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements.txt

# 2. Frontend
npm --prefix frontend ci

# 3. Configuration: create .env, then set OPENAI_API_KEY in it
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

On macOS or Linux, use `backend/.venv/bin/python`.

## Run

```powershell
# Terminal 1
cd backend
.venv\Scripts\python -m uvicorn app.main:app --port 8000

# Terminal 2
npm --prefix frontend run dev
```

Open http://localhost:5180. API documentation is at http://localhost:8000/docs.

The first start downloads the papers and embedding model and builds the index, which takes a few
minutes. Later starts load the saved index. **Restart the backend after editing `.env`.**

With Docker: `docker compose up --build`, then open the same address.

## After adding the API key

```powershell
backend\.venv\Scripts\python scripts\run_evaluation.py      # ten questions; uses paid API calls
backend\.venv\Scripts\python scripts\generate_report.py     # rebuilds the PDF with the new results
```

To include an answered chat in the report, save a screenshot as
`docs/screenshots/chat-answer.png` before generating it.

## Commands

| Task | Command |
|---|---|
| Ingest or update the index | `backend\.venv\Scripts\python scripts\ingest_documents.py [--force]` |
| Search metrics only, no key needed | `backend\.venv\Scripts\python scripts\run_evaluation.py --mode retrieval` |
| Backend tests | `cd backend; .venv\Scripts\python -m pytest` |
| Frontend tests | `npm --prefix frontend test` |
| Frontend production build | `npm --prefix frontend run build` |

## Where things are

| Path | Contents |
|---|---|
| `backend/app/services` | Ingestion, chunking, embeddings, FAISS, retrieval, generation, memory, feedback, evaluation |
| `backend/app/api` | REST routes, without business logic |
| `frontend/src` | React application |
| `evaluation/questions.json` | The ten questions and their reference facts |
| `evaluation/results` | Raw results of every run, as JSON and CSV |
| `evaluation/reports/Final_Report.pdf` | Final report |
| `docs` | [Architecture](docs/architecture.md), [implementation](docs/implementation.md), [evaluation](docs/evaluation.md) |

All settings are listed in `.env.example`. After changing chunk settings, rebuild the index from
the Documents page.

## Limits

- The API has no login. It is meant for local use; do not expose it to the internet.
- Run one backend process. Ingestion and evaluation locks are held in memory.
- Questions, retrieved passages and recent chat turns are sent to OpenAI to generate answers.
