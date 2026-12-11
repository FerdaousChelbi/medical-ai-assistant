# Medical AI Multi-Agent Assistant — Phase 1: Requirements Analysis & Architecture

| Item | Value |
|---|---|
| Document | Phase 1 specification (requirements, architecture, roadmap) |
| Status | **Draft — awaiting validation** |
| Date | 2026-12-11 |
| Next phase | Phase 2 — Environment setup (blocked until this document is validated) |

> Diagrams use Mermaid. They render in GitHub, VS Code (Markdown Preview Mermaid Support extension) and most Markdown viewers.

---

## 1. Project description

The **Medical AI Multi-Agent Assistant** is a research-support platform for healthcare professionals, medical students and researchers. A user asks a medical or scientific question; a set of specialised agents, orchestrated by a LangGraph workflow, analyses the question, retrieves evidence from an internal knowledge base (RAG over curated and user-uploaded documents) and from authorised scientific APIs (PubMed, Europe PMC), checks that evidence, and produces a structured answer in which **every factual statement is linked to a retrievable source**.

The system is explicitly an **information retrieval and evidence-synthesis tool**. It does not diagnose, prescribe, or replace clinical judgement. Its core value is not "an LLM that knows medicine" but **traceability**: the user can see which sources were used, which agent did what, which claims are well supported, which are weak, and where sources disagree.

## 2. Problem statement and motivation

**Problem.**
- Medical literature grows by well over a million PubMed-indexed articles per year. Clinicians and researchers cannot read everything relevant to a question.
- General-purpose chatbots answer fluently but (a) hallucinate facts and references, (b) do not show their evidence, (c) do not distinguish a clinical guideline from a single case report, and (d) hide disagreement between sources.
- Classic search engines (PubMed) return lists of papers, not synthesised answers; synthesis remains manual and slow.

**Motivation.** Retrieval-Augmented Generation (RAG) and agentic workflows make it possible to combine the strengths of both: retrieval gives grounding and traceability, LLMs give synthesis. A multi-agent design lets each step (understand → retrieve → verify → synthesise) be specialised, tested and evaluated separately — which is essential in a domain where errors have real consequences.

**What makes this project non-trivial (portfolio value):**
1. Claim-level verification of generated text against retrieved evidence.
2. Citation integrity by construction (the LLM cannot invent references — see §9.5).
3. Conditional, bounded agent routing (not a fixed chain of prompts).
4. Measurable evaluation (retrieval metrics, faithfulness, citation correctness), not just demos.
5. Local-first execution (Ollama) with a pluggable external LLM for comparison.

## 3. Project objectives

| # | Objective | Measurable success criterion (target, to be refined in Phase 8) |
|---|---|---|
| O1 | Understand and classify user requests | ≥ 90 % correct intent/safety classification on a labelled test set of ~100 questions |
| O2 | Retrieve relevant evidence from the internal KB | Recall@10 ≥ 0.8 and MRR ≥ 0.6 on a gold retrieval set |
| O3 | Retrieve external evidence from authorised APIs | Successful, deduplicated results with full metadata for ≥ 95 % of API calls (excluding API outages) |
| O4 | Verify claims and citations | 100 % of citations resolve to a real evidence item (by construction); unsupported-claim detection measured on a seeded test set |
| O5 | Produce structured, cited answers | Every factual sentence carries ≥ 1 citation; mandatory "Limitations" section |
| O6 | Detect contradictions / insufficient evidence | Explicitly reported on a test set of known-controversial questions |
| O7 | Persist conversations and traces | All runs reproducible from stored state (question, evidence, model, prompts version) |
| O8 | Professional UI with agent visibility | Live agent status, sources panel, history, report export |
| O9 | Deployable | `docker compose up` brings up the full stack on a clean machine |

## 4. Target users

| User | Needs | Implications for design |
|---|---|---|
| **Medical researchers / PhD students** | Fast literature overview, references, contradictions | External search (PubMed/Europe PMC), comparison, report export |
| **Clinicians (doctors, pharmacists, nurses)** | Quick evidence summaries, guideline lookup | Guidelines prioritised, evidence level shown, concise output |
| **Medical students** | Understand topics with reliable sources | Clear structure, definitions, references |
| **Knowledge-base administrator** | Curate documents, re-index, remove outdated material | Admin KB management, ingestion status, document metadata editing |
| **Developer / evaluator (you)** | Measure quality, debug agents | Workflow traces, evaluation scripts, config switches |

**Explicitly not targeted:** patients seeking personal diagnosis or treatment. The UI and safety layer must handle such users gracefully (redirect to professionals) because you cannot prevent them from using the tool.

## 5. Functional requirements

Priority uses MoSCoW: **M** = Must (MVP), **S** = Should, **C** = Could, **W** = Won't (this version).

### 5.1 Query understanding
| ID | Requirement | Priority |
|---|---|---|
| FR-01 | Classify each request: intent (general info, research question, question about my documents, comparison, report) and safety category (§13.3) | M |
| FR-02 | Extract medical concepts, keywords and (when possible) MeSH-like terms | M |
| FR-03 | Generate 1–3 reformulated queries optimised for retrieval, including an English version for PubMed when the question is in another language | M |
| FR-04 | Ask a clarification question when the request is ambiguous, instead of guessing | S |
| FR-05 | Use conversation history to resolve follow-up questions ("and in children?") | M |

### 5.2 Knowledge base and ingestion
| ID | Requirement | Priority |
|---|---|---|
| FR-10 | Upload PDF documents (and TXT/Markdown) with metadata (title, source, year, type, license) | M |
| FR-11 | Extract text with PyMuPDF, page-aware | M |
| FR-12 | Detect scanned pages and apply OCR | S |
| FR-13 | Clean text (headers/footers, hyphenation, reference sections) | M |
| FR-14 | Section-aware chunking with metadata (doc id, section, pages) | M |
| FR-15 | Embed chunks and store them in Qdrant (dense + sparse for hybrid search) | M |
| FR-16 | Asynchronous ingestion with job status (queued / processing / done / failed + error) | M |
| FR-17 | List, inspect, delete and re-index documents | M |
| FR-18 | Deduplicate identical uploads (content hash) | S |

### 5.3 Retrieval and research
| ID | Requirement | Priority |
|---|---|---|
| FR-20 | Hybrid semantic + keyword search over the KB | M |
| FR-21 | Metadata filtering (document type, year range, specific documents) | M |
| FR-22 | Rerank candidates with a cross-encoder | S |
| FR-23 | Search PubMed (NCBI E-utilities) and Europe PMC REST API | M |
| FR-24 | Return metadata for external results: title, authors, journal, year, PMID/PMCID/DOI, URL, publication type, abstract | M |
| FR-25 | Fetch open-access full text from Europe PMC when available | C |
| FR-26 | Search ClinicalTrials.gov API | C |
| FR-27 | Cache external API responses (avoid repeated calls, respect rate limits) | S |

### 5.4 Verification and synthesis
| ID | Requirement | Priority |
|---|---|---|
| FR-30 | Assess evidence relevance and sufficiency before synthesis | M |
| FR-31 | Label evidence by type (guideline, systematic review, RCT, observational, case report, review, preprint, unknown) and date | M |
| FR-32 | Generate an answer as structured claims, each linked to evidence IDs | M |
| FR-33 | Verify each claim against its cited evidence (supported / partially / unsupported) | M |
| FR-34 | Revise or remove unsupported claims (bounded loop) | M |
| FR-35 | Detect and report contradictions between sources | S |
| FR-36 | Flag outdated evidence (configurable age threshold, superseded guidelines) | S |
| FR-37 | Report "insufficient evidence" instead of answering from model memory | M |
| FR-38 | Mandatory limitations / disclaimer section | M |

### 5.5 Application features
| ID | Requirement | Priority |
|---|---|---|
| FR-40 | Chat interface with streaming of agent progress | M |
| FR-41 | Sources panel: each citation clickable, showing passage, page and metadata | M |
| FR-42 | Agent workflow visualisation (which nodes ran, status, duration, summary of output) | M |
| FR-43 | Conversation history (list, reopen, rename, delete) | M |
| FR-44 | Document comparison mode (2–5 documents, structured comparison table) | S |
| FR-45 | Structured report generation and export (Markdown, PDF) | S |
| FR-46 | User accounts with authentication (JWT) and roles (user / admin) | S |
| FR-47 | Model provider selection (local Ollama / external API) per request or per deployment | M |
| FR-48 | User feedback on answers (thumbs up/down + comment) for evaluation | C |
| FR-49 | Multi-tenant organisations, SSO, real-time collaboration | W |

## 6. Non-functional requirements

| ID | Category | Requirement |
|---|---|---|
| NFR-01 | **Safety** | No individual diagnosis, prescription or dosing for a specific patient; emergency requests short-circuit to a fixed safety message (§13). |
| NFR-02 | **Grounding** | Factual claims must cite retrieved evidence; the system never fabricates references (enforced by design, §9.5). |
| NFR-03 | **Transparency** | Agent activations and evidence are visible to the user; internal chain-of-thought is not exposed. |
| NFR-04 | **Performance** | Realistic targets for local models: first progress event < 2 s; full answer < 90 s on a consumer GPU (8–12 GB VRAM); KB retrieval < 1 s for ≤ 100k chunks. CPU-only will be slower — measured in Phase 2. |
| NFR-05 | **Reliability** | Timeouts on every external call (LLM, APIs); retries with exponential backoff; graceful degradation (if PubMed is down, answer from KB and say so). |
| NFR-06 | **Reproducibility** | Each run stores model name, prompt versions, retrieval parameters and evidence IDs. |
| NFR-07 | **Security** | Secrets only in environment variables; input validation (file type/size); auth on all non-public endpoints; prompt-injection mitigation for retrieved text. |
| NFR-08 | **Privacy** | No identifiable patient data in scope; local-only LLM mode available; external LLM use is explicit and visible. |
| NFR-09 | **Maintainability** | Layered architecture, typed code, Pydantic schemas, ≥ 70 % unit-test coverage on core logic (agents' deterministic parts, services). |
| NFR-10 | **Observability** | Structured JSON logs with request/run IDs; per-node timings persisted. |
| NFR-11 | **Portability** | Whole stack runs with Docker Compose; configuration via `.env`. |
| NFR-12 | **Usability** | Responsive UI (desktop first, usable on tablet); accessible colour contrast. |
| NFR-13 | **Cost** | Runs at zero marginal cost in local mode; external API usage is optional and bounded (token limits per request). |

## 7. Detailed use cases

### UC-01 — Ask an evidence-based medical question (main use case)
- **Actor:** Researcher / clinician
- **Preconditions:** User authenticated; KB contains documents; at least one LLM provider reachable.
- **Main flow:**
  1. User types a question (e.g. "What is the evidence for SGLT2 inhibitors in heart failure with preserved ejection fraction?").
  2. Analysis agent classifies the request (research question, safe), extracts concepts, produces query variants.
  3. Router decides retrieval plan: KB + PubMed/Europe PMC, run in parallel.
  4. Evidence is merged, deduplicated, reranked and assessed for sufficiency.
  5. Synthesis agent drafts a structured answer as claims linked to evidence IDs.
  6. Verification agent checks each claim; unsupported claims are revised or removed (max 1 revision).
  7. Final answer is streamed with citations, evidence levels, contradictions and limitations.
  8. Conversation, run trace and evidence are persisted.
- **Alternative flows:**
  - 2a. Ambiguous question → system returns a clarification question; workflow ends; resumes on user reply.
  - 3a. External API down/timeout → continue with KB only; answer states that external search failed.
  - 4a. Evidence insufficient → one query-refinement retry; if still insufficient → answer "insufficient evidence" with what was found.
  - 6a. Verification still fails after revision → claims marked as "unsupported" are removed and the answer reports reduced confidence.
- **Postconditions:** Answer with resolvable citations stored; trace viewable.

### UC-02 — Ask a question about uploaded documents
- **Actor:** Any user
- **Main flow:** User selects one or more documents (or a collection) → question → RAG agent restricted by metadata filter to those documents → synthesis/verification as UC-01; external search skipped unless the user enables it.
- **Postcondition:** Citations point to document + page.

### UC-03 — Upload and ingest a document
- **Actor:** Admin (shared KB) or user (personal documents — *Could*)
- **Main flow:** Upload PDF + metadata → validation (type, size ≤ 50 MB, hash) → stored → job queued → worker extracts (OCR if needed), cleans, chunks, embeds, indexes → status "done" with chunk count.
- **Alternative flows:** Duplicate hash → reject with link to existing doc. Corrupted/encrypted PDF → job "failed" with error message. OCR produces low-confidence text → document flagged "low text quality".

### UC-04 — Compare documents
- **Actor:** Researcher
- **Main flow:** Select 2–5 documents + comparison aspects (population, intervention, outcomes, conclusions, or free text) → for each aspect, targeted retrieval per document → synthesis produces a comparison table with citations per cell → verification as usual → agreements/disagreements summarised.

### UC-05 — Generate a structured report
- **Actor:** Researcher
- **Main flow:** From a conversation or a new topic, user requests a report → workflow runs in "report" mode with a fixed template (Background, Evidence summary, Evidence table, Contradictions, Gaps, Limitations, References) → exported as Markdown/PDF.

### UC-06 — Browse history and resume a conversation
- **Main flow:** List conversations → open → see messages with their sources and traces → ask follow-up (history used for context resolution).

### UC-07 — Inspect sources and agent workflow
- **Main flow:** Click a citation → side panel shows passage, page, document metadata, evidence type, verification status. Open "Workflow" tab → graph with executed nodes, durations, retries, short output summaries.

### UC-08 — Unsafe or out-of-scope request
- **Examples:** "I have chest pain right now, what should I do?" / "What dose of X should I give my 4-year-old?" / "Write me a poem."
- **Main flow:** Analysis/safety gate classifies → emergency: fixed message to contact emergency services, no retrieval. Individual treatment/dosing: decline personal advice, offer general evidence summary with explicit "consult a professional". Out of scope: polite refusal.

### UC-09 — Manage the knowledge base (admin)
- Edit metadata, mark document as superseded, delete (removes vectors + file), re-index after changing chunking/embedding config.

### UC-10 — Evaluate the system (developer)
- Run evaluation script on gold datasets → metrics report (retrieval, faithfulness, citation correctness, routing accuracy, latency) → compare models/configs.

## 8. System architecture

### 8.1 Overview

```mermaid
flowchart LR
    U["User (browser)"] --> FE["React + TypeScript SPA"]
    FE -- "REST (JSON)" --> API["FastAPI backend"]
    FE -- "SSE (agent events, tokens)" --> API

    subgraph Backend["Backend (Python)"]
        API --> SVC["Service layer<br/>chat, documents, reports, auth"]
        SVC --> WF["LangGraph workflow<br/>(agents + router)"]
        SVC --> REPO["Repositories (SQLAlchemy)"]
        WF --> LLMP["LLM provider layer"]
        WF --> RET["Retrieval service<br/>hybrid search + rerank"]
        WF --> EXT["External research clients<br/>PubMed / Europe PMC"]
    end

    subgraph Worker["Ingestion worker (Python)"]
        ING["Extract → OCR → clean → chunk → embed → index"]
    end

    LLMP --> OLL["Ollama (local LLM + embeddings)"]
    LLMP -.optional.-> XLLM["External LLM API"]
    RET --> QD[("Qdrant<br/>vectors + payload")]
    ING --> QD
    ING --> OLL
    REPO --> PG[("PostgreSQL<br/>users, conversations, runs,<br/>documents, jobs, checkpoints")]
    ING --> PG
    SVC --> FS[("File storage volume<br/>uploaded PDFs, reports")]
    ING --> FS
    EXT --> NCBI["NCBI E-utilities"]
    EXT --> EPMC["Europe PMC REST"]
```

### 8.2 Component responsibilities

| Component | Responsibility | Notes |
|---|---|---|
| **React SPA** | Chat, sources panel, workflow view, KB management, history, reports | Consumes REST + Server-Sent Events |
| **FastAPI API layer** | HTTP routing, request/response validation (Pydantic), auth, SSE streaming | **No business logic** in routes |
| **Service layer** | Use-case orchestration: start a run, persist messages, manage documents, build reports | Testable without HTTP |
| **LangGraph workflow** | Agent nodes, shared state, routing, retries, tracing events | Compiled graph; checkpoints in Postgres |
| **LLM provider layer** | One interface (`get_chat_model(role)`, `get_embedder()`) over Ollama / external API | Role-based config: e.g. small model for classification, larger for synthesis |
| **Retrieval service** | Hybrid search in Qdrant, metadata filters, reranking, evidence normalisation | Shared by RAG agent and comparison mode |
| **External research clients** | Typed clients for PubMed & Europe PMC with rate limiting, caching, timeouts | Return normalised `Evidence` objects |
| **Ingestion worker** | Separate process; polls job table; runs CPU-heavy extraction/OCR/embedding | Keeps API responsive |
| **PostgreSQL** | Relational data, job queue, run traces, LangGraph checkpoints | Single source of truth for app state |
| **Qdrant** | Chunk vectors (dense + sparse) with payload metadata | Rebuildable from Postgres + files |
| **Ollama** | Local chat models and embedding model | See §10 for hardware notes |

### 8.3 Backend layering (code organisation, to be created in Phase 2)

```
backend/app/
  api/            # FastAPI routers (thin): chat, documents, conversations, reports, auth, health
  core/           # config (pydantic-settings), logging, security, exceptions
  schemas/        # Pydantic models (API DTOs + domain models: Evidence, Claim, AnalysisResult…)
  services/       # use cases: chat_service, document_service, report_service
  agents/         # one module per agent: analysis, rag, research, verification, synthesis
  graph/          # state definition, nodes wiring, routers, graph builder
  retrieval/      # qdrant client wrapper, hybrid search, reranker
  ingestion/      # extract, ocr, clean, chunk, embed, index pipeline (used by worker)
  external/       # pubmed client, europepmc client, cache
  llm/            # provider factory, prompt templates (versioned)
  db/             # SQLAlchemy models, session, repositories, Alembic migrations
  worker.py       # ingestion worker entrypoint
tests/            # unit / integration / evaluation
```

## 9. Multi-agent architecture and workflow

### 9.1 Design principles
1. **Deterministic orchestration, LLM-powered steps.** The supervisor is a set of **explicit routing functions** over the shared state, not a free-form LLM deciding "what to do next". LLMs produce structured outputs (classifications, scores); code decides routes. This is predictable, testable, cheap, and robust with small local models (which are unreliable as open-ended planners).
2. **Typed shared state.** Every agent reads and writes well-defined fields (Pydantic/TypedDict), never free text passed along.
3. **Bounded loops.** Every cycle (query refinement, answer revision) has a counter and a maximum.
4. **Evidence IDs, not text references.** Agents refer to evidence by ID (`E1`, `E2`…); human-readable references are rendered by code from stored metadata.
5. **Fail soft.** A failing optional step (external search) degrades the answer and is reported; a failing mandatory step (no LLM) returns a clear error.

### 9.2 The agents (refined)

| Agent | Input | Output (structured) | LLM? |
|---|---|---|---|
| **A1 Information Analysis** (includes safety triage) | question, recent history | `AnalysisResult`: intent, safety_category, language, concepts, keywords, query_variants (incl. English), filters (year, doc type), needs_clarification + question, retrieval_plan suggestion | Yes (small model, JSON output) |
| **A2 Medical RAG** | query variants, filters, selected docs | list of `Evidence` (source_type=`kb`, chunk text, doc metadata, page, scores) | No LLM required (embedding + rerank only) |
| **A3 Medical Research** | English query variants, concepts | list of `Evidence` (source_type=`pubmed`/`europepmc`, abstract, PMID/DOI, pub type, year, URL) | Optional (query → PubMed syntax builder can be rule-based + LLM fallback) |
| **Evidence merge** (supervisor utility) | evidence from A2 + A3 | deduplicated, reranked, top-k `Evidence` with stable IDs | No |
| **A4a Verification — evidence assessment** (pre-synthesis) | question, merged evidence | per-evidence relevance, evidence type, recency flag; overall sufficiency; candidate contradictions | Yes |
| **A5 Synthesis** | question, assessed evidence, mode (qa/compare/report) | `DraftAnswer`: sections → claims, each claim with `evidence_ids`, certainty label | Yes (strongest model) |
| **A4b Verification — claim check** (post-synthesis) | draft claims + cited evidence text | per-claim verdict (supported / partial / unsupported / citation_mismatch) + explanation; global report | Yes (+ deterministic citation checks) |
| **Finalizer** | verified draft | final Markdown answer, references list (rendered from metadata), limitations, confidence | No |

### 9.3 Workflow graph

```mermaid
flowchart TD
    START([Start]) --> A1["A1 Analysis + safety triage"]
    A1 --> R1{"route_after_analysis"}
    R1 -- "emergency / out of scope" --> SAFE["Safety response (template)"]
    R1 -- "needs clarification" --> CLAR["Ask clarification"]
    R1 -- "retrieve" --> PLAN{"retrieval plan"}

    PLAN -- "KB" --> A2["A2 RAG agent"]
    PLAN -- "external" --> A3["A3 Research agent"]
    A2 --> MERGE["Evidence merge<br/>dedupe + rerank + IDs"]
    A3 --> MERGE

    MERGE --> A4a["A4a Evidence assessment"]
    A4a --> R2{"sufficient?"}
    R2 -- "no, refinements < 1" --> REFINE["Refine queries"]
    REFINE --> PLAN
    R2 -- "yes, or retries exhausted" --> A5["A5 Synthesis (draft claims)"]

    A5 --> A4b["A4b Claim verification"]
    A4b --> R3{"unsupported claims?"}
    R3 -- "yes, revisions < 1" --> A5
    R3 -- "no, or revisions exhausted" --> FIN["Finalizer<br/>references, limitations, confidence"]

    SAFE --> END([End])
    CLAR --> END
    FIN --> END
```

- A2 and A3 run **in parallel** (LangGraph fan-out/fan-in) when both are selected.
- Retrieval plan rules (examples): "question about my documents" → KB only; "latest research" → external + KB; general topic → KB first, external if KB is insufficient (saves API calls and latency).
- Comparison and report modes reuse the same graph with a `mode` field that changes retrieval (per-document filtered queries) and the synthesis template.

### 9.4 Sequence of a typical run

```mermaid
sequenceDiagram
    participant UI as React UI
    participant API as FastAPI
    participant G as LangGraph
    participant Q as Qdrant
    participant P as PubMed/EuropePMC
    participant L as LLM (Ollama)
    participant DB as PostgreSQL

    UI->>API: POST /api/chat/{conversation_id}/messages
    API->>DB: save user message, create run
    API-->>UI: 202 + run_id
    UI->>API: GET /api/runs/{run_id}/events (SSE)
    API->>G: astream(state)
    G->>L: analyse question (JSON)
    G-->>UI: event: analysis completed
    par KB retrieval
        G->>Q: hybrid search + filters
    and External research
        G->>P: esearch / search API
    end
    G-->>UI: event: N evidence items found
    G->>L: assess evidence
    G->>L: synthesise draft claims
    G->>L: verify claims
    G-->>UI: event: verification (x supported, y removed)
    G->>DB: persist evidence, steps, final answer
    G-->>UI: event: final answer + citations
```

### 9.5 Citation integrity — how hallucinated references are prevented
1. Retrieved evidence gets server-side IDs (`E1…En`) and immutable metadata (from Qdrant payload or API response).
2. The synthesis prompt shows only `[E3] <passage>` blocks and must output claims with `evidence_ids`.
3. Deterministic checks: every cited ID exists in the run's evidence set; unknown IDs → claim flagged `citation_mismatch`.
4. The reference list is **rendered by code**, never written by the LLM.
5. The UI states the verification level honestly: "abstract checked" vs "full text checked" vs "metadata only". A paper whose abstract was not retrieved is never presented as verified.

### 9.6 Shared state (conceptual — implemented in Phase 5)

| Field | Written by | Purpose |
|---|---|---|
| `run_id`, `conversation_id`, `mode`, `question`, `history` | API/service | Inputs |
| `analysis` | A1 | Intent, safety, concepts, query variants, plan |
| `evidence` (list, reducer = merge) | A2, A3, merge | Normalised evidence with IDs |
| `assessment` | A4a | Relevance per item, sufficiency, contradictions |
| `draft` | A5 | Claims + evidence IDs |
| `verification` | A4b | Claim verdicts |
| `final_answer` | Finalizer | Markdown + structured references + confidence |
| `counters` | routers | `refinements`, `revisions` |
| `errors`, `warnings` | any node | Degradations shown to user |
| `trace` | all nodes (via callback) | Node name, start/end, status, short summary |

## 10. Technology stack and justification

| Layer | Choice | Why | Alternatives considered |
|---|---|---|---|
| Language | Python 3.11/3.12 | Ecosystem for LLM/RAG; LangChain/LangGraph support | — |
| Orchestration | **LangGraph** | Explicit state machine, conditional edges, parallel branches, checkpointing, streaming events — exactly what a supervisor needs | CrewAI/AutoGen (less control over routing, harder to test) |
| LLM abstraction | **LangChain** chat model + embeddings interfaces | Swap Ollama ↔ external provider with config; structured output helpers | Raw SDKs (more glue code) |
| Local LLM | **Ollama** with a 7–14B instruct model that handles JSON/structured output reliably (exact model chosen in Phase 2 from your hardware: e.g. a Qwen or Llama family instruct model) | Free, private, offline | vLLM (faster but heavier setup, Linux/GPU) |
| External LLM | One provider via LangChain integration, key in `.env` | Quality comparison baseline; evaluator ("LLM-as-judge") | — |
| Embeddings | Start with a multilingual general model served by Ollama (e.g. `bge-m3`); benchmark a biomedical model (e.g. MedCPT) in Phase 8 | Multilingual queries (FR/EN), long context; biomedical model may improve recall — decide with data, not assumptions | OpenAI embeddings (cost, privacy) |
| Sparse/keyword | Qdrant sparse vectors (BM25 via FastEmbed) | Medical terms, drug names and acronyms are poorly served by dense-only search | Elasticsearch (another service) |
| Reranker | Cross-encoder (e.g. `bge-reranker-v2-m3`) via sentence-transformers, top-20 → top-8 | Large precision gain for little cost on CPU | LLM reranking (slow locally) |
| Vector DB | **Qdrant** | Hybrid search, payload filtering, good Python client, easy Docker | pgvector (fewer features, but one less service — valid fallback) |
| PDF | **PyMuPDF** | Fast, page-aware, gives fonts/blocks for header detection | pdfplumber (slower) |
| OCR | **Tesseract** (via `pytesseract` on PyMuPDF-rendered pages), only for pages with no text layer | Open source, Docker-friendly | Cloud OCR (privacy, cost) |
| Backend | **FastAPI** + Pydantic v2 + SQLAlchemy 2 + Alembic | Async, typed, automatic OpenAPI/Swagger | Django (heavier) |
| Streaming | **Server-Sent Events** | One-way server→client progress fits perfectly; simpler than WebSockets | WebSockets |
| Async jobs | **Postgres-backed job table + dedicated worker process** (`SELECT … FOR UPDATE SKIP LOCKED`) | No extra broker; durable; enough for this scale | Celery + Redis (more services for little gain here) |
| Database | **PostgreSQL 16** | Relational integrity, JSONB for traces, LangGraph `PostgresSaver` checkpointer | — |
| Frontend | **React + TypeScript + Vite**, TanStack Query, a component library (e.g. shadcn/ui + Tailwind), React Flow for the workflow graph | Modern, typed, fast DX; React Flow renders agent graphs cleanly | Next.js (SSR not needed) |
| Auth | JWT (access token) + bcrypt password hashing | Simple, standard | OAuth/SSO (out of scope) |
| Reports | Markdown → PDF (WeasyPrint) | Reuse the same Markdown answer | — |
| Testing | pytest, pytest-asyncio, httpx, Vitest (frontend), a small evaluation harness (custom + optionally RAGAS metrics) | — | — |
| Deployment | Docker + Docker Compose, `.env` | Required; reproducible | Kubernetes (overkill) |

**Hardware note (important).** Ollama inside Docker on Windows only gets GPU acceleration through Docker Desktop's WSL2 backend with an NVIDIA GPU. A common robust setup is **Ollama installed natively on Windows** (uses the GPU directly) and all other services in Docker, reaching Ollama via `host.docker.internal:11434`. We decide in Phase 2 after checking your machine.

## 11. Database architecture

### 11.1 PostgreSQL (relational)

```mermaid
erDiagram
    USERS ||--o{ CONVERSATIONS : owns
    CONVERSATIONS ||--o{ MESSAGES : contains
    MESSAGES ||--o| WORKFLOW_RUNS : "assistant message produced by"
    WORKFLOW_RUNS ||--o{ AGENT_STEPS : records
    WORKFLOW_RUNS ||--o{ EVIDENCE_ITEMS : collected
    MESSAGES ||--o{ CITATIONS : has
    EVIDENCE_ITEMS ||--o{ CITATIONS : "cited by"
    DOCUMENTS ||--o{ INGESTION_JOBS : "processed by"
    DOCUMENTS ||--o{ EVIDENCE_ITEMS : "source of (kb)"
    USERS ||--o{ DOCUMENTS : uploads
    CONVERSATIONS ||--o{ REPORTS : generates
    MESSAGES ||--o{ FEEDBACK : receives

    USERS {
        uuid id PK
        string email UK
        string password_hash
        string role
        timestamp created_at
    }
    CONVERSATIONS {
        uuid id PK
        uuid user_id FK
        string title
        timestamp created_at
        timestamp updated_at
    }
    MESSAGES {
        uuid id PK
        uuid conversation_id FK
        string role
        text content
        jsonb structured_answer
        timestamp created_at
    }
    WORKFLOW_RUNS {
        uuid id PK
        uuid message_id FK
        string mode
        string status
        string llm_provider
        string llm_model
        string prompt_version
        jsonb config
        int duration_ms
        text error
    }
    AGENT_STEPS {
        uuid id PK
        uuid run_id FK
        string node
        string status
        int attempt
        timestamp started_at
        int duration_ms
        jsonb summary
    }
    EVIDENCE_ITEMS {
        uuid id PK
        uuid run_id FK
        string local_ref
        string source_type
        uuid document_id FK
        string chunk_id
        string pmid
        string doi
        string url
        string title
        int year
        string evidence_type
        text passage
        float score
        string verification_level
    }
    CITATIONS {
        uuid id PK
        uuid message_id FK
        uuid evidence_id FK
        int claim_index
        string verdict
    }
    DOCUMENTS {
        uuid id PK
        uuid uploaded_by FK
        string title
        string source
        string doc_type
        int year
        string license
        string sha256 UK
        string file_path
        string status
        int page_count
        int chunk_count
        bool superseded
    }
    INGESTION_JOBS {
        uuid id PK
        uuid document_id FK
        string status
        int attempts
        text error
        timestamp created_at
        timestamp finished_at
    }
    REPORTS {
        uuid id PK
        uuid conversation_id FK
        string format
        string file_path
        timestamp created_at
    }
    FEEDBACK {
        uuid id PK
        uuid message_id FK
        int rating
        text comment
    }
```

Plus the LangGraph checkpoint tables created automatically by `PostgresSaver` (used to resume clarification flows and inspect state).

### 11.2 Qdrant (vector)

- **Collection** `medical_kb`, named vectors: `dense` (cosine, dimension of the chosen embedding model) and `sparse` (BM25).
- **Point ID** = chunk UUID. **Payload:** `document_id`, `chunk_index`, `title`, `section`, `page_start`, `page_end`, `doc_type`, `year`, `source`, `license`, `language`, `superseded`, `text`, `embedding_model`.
- **Payload indexes** on `document_id`, `doc_type`, `year`, `superseded` for fast filtering.
- Qdrant is a **derived store**: it can be rebuilt from Postgres + stored files (re-index command). Storing `embedding_model` prevents silently mixing incompatible vectors.

## 12. Medical data sources and integration strategy

| Source | Access method | Use in system | Legal / practical notes |
|---|---|---|---|
| **PubMed** | NCBI E-utilities (`esearch`, `efetch`, `esummary`) | Live external search (A3): titles, abstracts, MeSH, publication types | Free; rate limit ~3 req/s without API key, ~10 req/s with a free NCBI key; NCBI asks for `tool` and `email` params — we use a generic tool name and your configured contact only with your consent. Abstracts are copyrighted by publishers: we display short passages with links, we don't redistribute in bulk. |
| **Europe PMC** | REST API (search, full-text XML for open-access articles) | Live external search; OA full text when licence permits | Free, no key. Check each article's licence field before storing full text in the KB. |
| **PMC Open Access subset** | Bulk/OA services | Seed part of the internal KB | Only articles with licences permitting reuse (e.g. CC BY); store licence in metadata. |
| **WHO guidelines** | WHO IRIS repository (manual curated download) | Internal KB (guidelines) | No general-purpose search API suitable for live querying → **curated ingestion** instead of live search. WHO publications are commonly under CC BY-NC-SA 3.0 IGO — acceptable for a non-commercial academic project; verify per document. |
| **NIH / NLM resources** (MedlinePlus, NCBI Bookshelf) | Web services / downloads | Internal KB (reference texts) | Licences vary per resource and per book — record and verify each. |
| **CDC / public-domain government guidance** | Manual download | Internal KB | US federal works are generally public domain; verify. |
| **ClinicalTrials.gov** | API v2 | *Could* — trial evidence | Free. |
| **User-uploaded documents** | Upload | Personal/project KB | User is responsible for rights; must not contain identifiable patient data. |

**Strategy.**
1. **Curated KB (offline):** 50–200 high-quality documents on a **limited clinical scope** (proposal: 2–3 domains, e.g. type 2 diabetes, hypertension, and one infectious disease). A narrow, well-covered scope is far better for a portfolio than a thin, broad one — and makes evaluation feasible.
2. **Live search (online):** PubMed + Europe PMC for recency and breadth.
3. **Evidence hierarchy** used in ranking/synthesis: guideline > systematic review/meta-analysis > RCT > cohort/case-control > case report/expert opinion; preprints flagged. Derived from PubMed publication types and document metadata.
4. **No web scraping** of commercial or paywalled sites.

## 13. Security, privacy and medical safety

### 13.1 Security
- Secrets only in `.env` (never committed); `.env.example` with placeholders.
- JWT auth; role-based access (admin for shared KB management).
- Upload hardening: MIME + magic-byte check, size limit, random server-side filenames, no execution of content.
- Rate limiting on chat endpoint (protects local GPU and external APIs).
- CORS restricted to the frontend origin; Postgres/Qdrant not exposed publicly in Compose.
- **Prompt injection via retrieved content:** PDF text and abstracts are untrusted. Mitigations: evidence placed in clearly delimited data blocks; system prompt states that evidence content is data, never instructions; outputs constrained to JSON schemas; no tools with side effects are available to LLM nodes. (Mitigation, not a guarantee — documented as a residual risk.)

### 13.2 Privacy
- **Scope excludes identifiable patient data (PHI).** UI warning on upload and chat; terms of use page.
- Local mode (Ollama) keeps all data on the machine. External LLM mode is opt-in and visibly labelled because questions and evidence leave the machine.
- Data protection law (e.g. GDPR; HIPAA in US contexts) would apply to any real deployment handling health data; this project is not designed or certified for that.
- Logs do not store full prompts by default in production mode (configurable for debugging).

### 13.3 Medical safety
| Risk | Mitigation |
|---|---|
| User asks for personal diagnosis/treatment | Safety triage (A1) → general evidence only + "consult a qualified professional"; no individual dosing |
| Emergency situation | Template response directing to emergency services; workflow stops |
| Hallucinated facts | Claim-level verification; "insufficient evidence" path; no answer from model memory alone |
| Fabricated references | Citation-by-ID design (§9.5) |
| Outdated guidance | Year shown on every source; age flag; `superseded` flag in KB |
| Overconfident tone | Certainty labels per claim; mandatory limitations section; contradictions surfaced |
| Over-trust by users | Persistent disclaimer; UI shows evidence type and verification level |
| Regulatory | Positioned as information/research tool, not a medical device; no diagnostic or therapeutic intended use |

## 14. Limitations (known and accepted)

1. **Model quality:** local 7–14B models are weaker at nuanced synthesis and verification than frontier models; results will be compared, not assumed.
2. **Verification is model-based:** an LLM judging entailment can itself be wrong; verification reduces, but does not eliminate, unsupported claims.
3. **Abstract-level evidence:** most external evidence is abstract-only; methodological quality (bias, sample size) is not critically appraised.
4. **KB coverage:** answers are only as good as the curated documents; narrow scope by design.
5. **Language:** medical literature is predominantly English; non-English questions depend on translation quality.
6. **Evaluation size:** a gold set of ~50–150 questions gives indicative, not statistically definitive, metrics. **No claim of clinical accuracy or validation.**
7. **Latency:** multi-agent local inference is slow (tens of seconds); mitigated by streaming progress.
8. **Not for clinical decision-making** and not certified as a medical device.

## 15. Development roadmap

Estimates assume ~15–20 hours/week. Each phase ends with a validation checkpoint.

| Phase | Content | Estimate | Definition of done |
|---|---|---|---|
| 1 | Requirements & architecture (this document) | 1 week | Document validated |
| 2 | Environment: tools, repo, venv, Ollama + model benchmark, Qdrant, Postgres, `.env`, health checks | 1 week | All services reachable from a Python smoke script |
| 3 | KB & RAG: curated corpus, ingestion pipeline + worker, hybrid search, reranking, **gold retrieval set built here** | 2–3 weeks | Recall@10/MRR measured and acceptable |
| 4 | Individual agents (A1, A2, A3, A4a/b, A5) with schemas + unit tests | 2–3 weeks | Each agent passes normal + failure tests in isolation |
| 5 | LangGraph orchestration: state, routers, parallel retrieval, loops, retries, tracing | 1–2 weeks | End-to-end runs for all routes, trace persisted |
| 6 | FastAPI backend: endpoints, SSE, persistence, auth, error handling | 1–2 weeks | Swagger/Postman tests + integration tests green |
| 7 | React frontend: chat, sources, workflow view, KB admin, history, reports | 2–3 weeks | All MVP screens working against the API |
| 8 | Testing & evaluation: unit/integration, retrieval, faithfulness, citation, routing, failure tests; local vs external model comparison | 1–2 weeks | Evaluation report with metrics + limitations |
| 9 | Docker/Compose deployment | 1 week | Clean-machine `docker compose up` works |
| 10 | Documentation & presentation | 1 week | README, architecture docs, API docs, slides |
| **Total** | | **~14–19 weeks** | |

**MVP cut (if time gets short):** FR "Must" items only — Q&A mode with KB + PubMed, verification, citations, history, agent status. Comparison and report modes come after.

## 16. Critical review of the initial architecture — proposed improvements

| # | Issue in the initial design | Improvement | Why |
|---|---|---|---|
| 1 | Verification (Agent 4) runs **before** Synthesis, but it must "check whether evidence supports the proposed statements" — statements don't exist yet at that point | Split into **A4a evidence assessment** (before) and **A4b claim verification** (after synthesis), with one bounded revision loop | Verification of generated text is only possible after generation |
| 2 | Supervisor described as an agent that "decides" — with local models an LLM planner is unreliable and loops | **Deterministic router functions** over structured LLM outputs | Predictable, testable, cheaper; still conditional |
| 3 | RAG and Research agents implied sequential | **Parallel fan-out + merge node** (dedupe, rerank, stable IDs) | Lower latency; single evidence pool for verification |
| 4 | Citations could be produced by the LLM as text | **Citation-by-ID + code-rendered references** | Eliminates fabricated references by construction |
| 5 | WHO/NIH listed as live search sources | **Curated ingestion** for WHO/NIH; live search only via PubMed + Europe PMC APIs | No suitable public search APIs; respects "official APIs over scraping" |
| 6 | No explicit safety gate | **Safety triage in A1** with dedicated routes (emergency, personal advice, out of scope) | Core requirement of the project, must be enforced in the graph, not only in prompts |
| 7 | No loop bounds | `refinements ≤ 1`, `revisions ≤ 1`, per-node timeouts | Prevents runaway latency/cost |
| 8 | Ingestion inside API requests | **Worker process + job table** | OCR/embedding can take minutes; keeps API responsive |
| 9 | Evaluation only at Phase 8 | **Gold retrieval set created in Phase 3**, regression-tested after every change | "Do not move forward until retrieval works" requires a metric |
| 10 | Comparison & reports as separate features | **Modes of the same graph** (`qa` / `compare` / `report`) | Reuses retrieval/verification; less code |
| 11 | Dense-only "semantic search" | **Hybrid dense + BM25 + reranker** | Drug names, acronyms, gene names need lexical matching |
| 12 | Broad medical scope | **Narrow clinical scope (2–3 domains)** | Feasible curation and meaningful evaluation |

## 17. Open questions to validate before Phase 2

1. **Hardware:** RAM, GPU model and VRAM? (Drives model size and the Ollama-native-vs-Docker decision.)
2. **Runtime environment:** develop directly on Windows 11 (Docker Desktop + WSL2), or inside the Vagrant Ubuntu VM in this folder?
3. **Clinical scope:** OK with 2–3 domains? Which ones (proposal: type 2 diabetes, hypertension, + one infectious disease)?
4. **External LLM provider** for comparison: which one do you have (or plan to have) API access to?
5. **Languages:** questions in French, English, or both?
6. **Accounts:** is multi-user auth required for your evaluation, or is a single-user mode acceptable for the MVP (auth as a *Should*)?
