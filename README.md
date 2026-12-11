# MedEvidence AI: Medical Multi-Agent Research Assistant

An evidence-first assistant for healthcare professionals and researchers. Specialised agents, orchestrated with **LangGraph**, work together on each question:

1. They analyse the question.
2. They search a private **knowledge base** (hybrid RAG on Qdrant) and the **scientific literature** (PubMed, Europe PMC) in parallel.
3. They check every claim against the passages it cites.
4. They return a structured answer whose references are built **from stored metadata, never written by the model**.

> **Not a medical device.** This tool does not diagnose, prescribe or replace clinical judgement. Do not enter identifiable patient data. No regulatory compliance (GDPR, HIPAA, MDR/FDA) is claimed. Authentication is not implemented: run it on a trusted machine or network only.

---

## Features

| Module | What it does |
|---|---|
| **Dashboard** | Real counts (documents, chunks, conversations, runs, research sessions, reports), average workflow time, recent activity, service status |
| **Medical AI Assistant** | Chat with live workflow progress (SSE). Answers contain verified claims, clickable citations, a confidence level, contradictions, evidence gaps, limitations and a disclaimer. Explicit *insufficient evidence*, *clarification* and *safety redirect* outcomes. Filters: external search on/off, year, selected documents |
| **Knowledge Base** | Upload PDF/TXT/MD (validation, de-duplication by SHA-256, OCR fallback), import open-access full text from Europe PMC (CC licences only), indexing status, re-index, delete (vectors + file + rows), semantic search |
| **Scientific Research** | Live PubMed + Europe PMC search, de-duplication, metadata, abstracts, evidence-type badges, links, LLM comparison of 2–5 selected publications, add OA full text to the KB |
| **Workflow visualisation** | Supervisor → Analysis → RAG ‖ Research → Verification → Synthesis, with per-agent status, durations, summaries, routing decisions and failures (no chain-of-thought) |
| **Reports** | Structured report (question, summary, findings, evidence table, comparisons, verification, limitations, references) with PDF export |
| **History** | Persistent conversations: filter, open, rename, delete |
| **Settings** | Provider choice (local Ollama / OpenAI-compatible API), service health, retrieval and workflow parameters, privacy notice |

## Architecture

```mermaid
flowchart LR
  UI[React + TS + Tailwind<br/>Vite / nginx] -- REST + SSE --> API[FastAPI]
  API --> SVC[Services]
  SVC --> G[LangGraph workflow]
  SVC --> W[Ingestion worker]
  G --> LLM{{LLM provider<br/>Ollama · OpenAI-compatible}}
  G --> R[Retriever<br/>dense + BM25 + RRF + cross-encoder]
  G --> EXT[PubMed E-utilities<br/>Europe PMC REST]
  W --> X[PyMuPDF extraction · OCR<br/>cleaning · chunking]
  X --> Q[(Qdrant)]
  R --> Q
  SVC --> PG[(PostgreSQL)]
```

### Agent workflow (LangGraph)

```mermaid
flowchart TD
  A[Analysis agent<br/>intent · safety · language · queries] --> S{Supervisor<br/>deterministic routing}
  S -- emergency / personal advice --> SR[Safety response]
  S -- ambiguous --> CL[Clarification]
  S -- retrieve --> RAG[RAG agent] & RES[Research agent]
  RAG --> M[Merge · de-dup · rerank · E-ids]
  RES --> M
  M --> EA[Evidence assessment<br/>relevance · sufficiency · age]
  EA -- insufficient, 1 refinement max --> QR[Query refinement] --> RAG & RES
  EA -- still insufficient --> F
  EA -- sufficient --> SY[Synthesis agent<br/>claims cite E-ids only]
  SY --> V[Verification agent<br/>citation-id check + entailment]
  V -- unsupported claims, 1 revision max --> SY
  V --> F[Finalize<br/>drop unsupported · number refs from metadata · confidence]
```

Key design decisions:
- **Deterministic supervisor.** Routing is code over typed state, so it is testable and reproducible. The LLM is used only where language understanding is needed.
- **Citation by id.** The model can cite only `E1…En`. Unknown ids are flagged as `citation_error` without asking the model. References (title, authors, PMID, URL, section) are rendered from stored metadata.
- **Verification never fabricates.** If the verification model fails, claims are marked `not_verified`, never `supported`.
- **Bounded loops.** At most 1 query refinement and 1 answer revision.
- **Rule-based safety first.** Emergencies are detected by EN/FR rules (accent-insensitive) and answered immediately, without waiting for the model. The LLM label can add, but not remove, a safety flag only when the question refers to a person.
- **Prompt-injection mitigation.** Retrieved text is wrapped in `<evidence>` blocks and declared as untrusted data. This mitigates injection but does not guarantee against it.

The full requirements and architecture rationale are in [docs/01-phase1-requirements-and-architecture.md](docs/01-phase1-requirements-and-architecture.md).

## Tech stack

Python 3.11 · FastAPI · Pydantic v2 · SQLAlchemy 2 · LangGraph / LangChain · Ollama (`qwen2.5:3b` by default) · OpenAI-compatible API · Qdrant (named dense + sparse vectors) · fastembed (`bge-small-en-v1.5`, BM25, `ms-marco-MiniLM-L-6-v2` reranker, all CPU/ONNX) · PostgreSQL 16 · PyMuPDF (+ Tesseract OCR) · React 19 · TypeScript · Vite · Tailwind 4 · TanStack Query · Docker Compose.

## Quick start

### Prerequisites

- Docker Desktop
- Ollama ([ollama.com](https://ollama.com)), installed on the host
- Python 3.11 and Node 20+ for local development only

Pull the model once:

```powershell
ollama pull qwen2.5:3b
```

### Option A: everything in Docker

```powershell
Copy-Item .env.example .env
```

```powershell
docker compose up -d --build
```

Open http://localhost:8090 (change it with `FRONTEND_PORT` in `.env`). The backend reaches the host's Ollama through `host.docker.internal:11434`; override it with `OLLAMA_DOCKER_URL` in `.env`. On first use the embedding models (~200 MB) are downloaded into `data/models`.

### Option B: local development (Windows PowerShell)

Start the databases:

```powershell
docker compose up -d postgres qdrant
```

Set up and run the backend:

```powershell
cd backend; py -3.11 -m venv .venv; .venv\Scripts\pip install -r requirements-dev.txt
```

```powershell
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then the frontend, in a second terminal:

```powershell
cd frontend; npm install; npm run dev
```

Open http://localhost:5173. The Vite dev server proxies `/api` to the backend.

### Using an external model (optional)

Set `OPENAI_API_KEY`, `OPENAI_BASE_URL` and `OPENAI_MODEL` in `.env`, then restart the backend. The provider becomes selectable in the assistant and in Settings. With this provider, questions and retrieved evidence are sent to the external service.

## Configuration

All settings are environment variables; see [.env.example](.env.example). The most relevant:

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | Default provider (`ollama` or `openai`) |
| `OLLAMA_MODEL` / `OLLAMA_NUM_CTX` | `qwen2.5:3b` / `6144` | Local model and context size |
| `RAG_TOP_K`, `EVIDENCE_MAX_ITEMS` | 8, 8 | Retrieval depth and evidence passed to synthesis |
| `MIN_RELEVANT_EVIDENCE` | 2 | Minimum relevant items before answering |
| `MAX_QUERY_REFINEMENTS`, `MAX_ANSWER_REVISIONS` | 1, 1 | Loop bounds |
| `OUTDATED_AFTER_YEARS` | 10 | Sources older than this are flagged |
| `NCBI_API_KEY`, `NCBI_EMAIL` | empty | Optional; raise PubMed rate limits |
| `MAX_UPLOAD_MB`, `OCR_ENABLED` | 25, true | Upload limits / OCR |

## Testing and evaluation

```powershell
cd backend; .venv\Scripts\python -m pytest
```

There are **59 tests**. They run offline in about 20 s, using SQLite, in-memory Qdrant, the real embedding models, a scripted fake LLM and synthetic documents. They cover:
- cleaning, chunking, PDF extraction, indexing and hybrid retrieval, reranking
- safety rules, analysis fallbacks, PubMed XML parsing, evidence typing, de-duplication
- citation checks, verification failure handling, finalisation
- LangGraph routing (parallel fan-out, safety short-circuit, clarification, document scope, external failure, refinement loop, revision loop, fabricated citations, synthesis failure, consistency)
- API and DB integration (upload, validation, duplicate, index, search, delete without orphan vectors, chat, SSE replay, history, follow-ups, report + PDF, dashboard, research, compare, interrupted-run recovery)

Frontend:

```powershell
cd frontend; npm test
```

Evaluations on the live stack, written to `backend/evaluation/results/`:

```powershell
cd backend; .venv\Scripts\python -m evaluation.rag_eval; .venv\Scripts\python -m evaluation.safety_eval
```

Measured results and their limits are in [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Project layout

```
backend/app/
  agents/      analysis, safety, rag_agent, research_agent, verification, synthesis
  graph/       LangGraph state, workflow, tracing + SSE event bus
  rag/         extraction, cleaning, chunking, embeddings, vector_store, retriever, ingestion
  research/    PubMed, Europe PMC, rate-limited HTTP client, publication model
  services/    chat, documents, ingestion worker, research, reports
  api/         FastAPI routers      llm/  provider abstraction + prompts
backend/tests/ backend/evaluation/
frontend/src/  pages, components, hooks, services, types
docs/          phase 1 requirements & architecture
```

## Limitations

- A 3B local model on CPU is slow (4–24 minutes per full answer measured on a 4-core laptop) and weaker at synthesis than large models. Verification by the model can itself be wrong.
- External publications are assessed from their **abstracts only**. There is no critical appraisal of methodology or risk of bias.
- The WHO and NIH sources from the original brief are not integrated as live APIs. Only PubMed (NIH/NLM) and Europe PMC are queried.
- Single-user, no authentication, no LangGraph checkpointing. An interrupted run is marked failed on restart.
