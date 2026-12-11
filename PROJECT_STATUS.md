# Project status

_Last updated: 2026-12-11. Every "Verified" item below was exercised during development. The method is stated. Nothing is marked verified on the basis of code review alone._

Test machine: Windows 11, Intel i3-1215U (CPU only), 7.7 GB RAM, Ollama `qwen2.5:3b`.

## Definition of done

| Criterion | Status | How it was verified |
|---|---|---|
| Backend starts | ✅ Verified | uvicorn on :8000; `/api/health` reports DB, Qdrant and Ollama reachable |
| Frontend starts | ✅ Verified | Vite dev server; `npm run build` (tsc + vite) passes; pages exercised in a browser |
| Databases connect | ✅ Verified | PostgreSQL 16 + Qdrant 1.20.1 (Docker); health endpoint + API tests |
| A PDF uploads and indexes | ✅ Verified | API test with a synthetic PDF (upload → worker → indexed → search → delete, no orphan vectors); live imports of 4 open-access articles (235 chunks) |
| A question is answered from the UI | ✅ Verified | Live UI runs through the Docker stack (see below) |
| RAG retrieves relevant evidence | ✅ Verified | Retrieval evaluation (below) + live runs |
| LangGraph workflow executes | ✅ Verified | 11 routing tests + live runs with parallel RAG/Research |
| External research returns real metadata | ✅ Verified | Live PubMed + Europe PMC searches (e.g. PMIDs 34449189, 36027570, 36434426) |
| Verification runs | ✅ Verified | Live run: 2/2 claims `supported`; tests for unsupported, fabricated-citation and model-failure cases |
| Citations are traceable | ✅ Verified | References rendered from stored metadata with PMID/PMCID links, KB section; Sources panel shows the cited passage |
| History persists | ✅ Verified | PostgreSQL; conversations reopened in the UI after backend restarts |
| Report exports | ✅ Verified | Live report from a real answer → 2-page PDF (visually checked); API test |
| Tests pass | ✅ Verified | Backend 59/59 (pytest), frontend 4/4 (vitest) |
| `docker compose` starts | ✅ Verified | Full stack in containers; see "Docker" below |

## Live end-to-end runs (local model, CPU)

| Question | Route | Result | Time |
|---|---|---|---|
| "What blood pressure thresholds are used to define hypertension in children and adolescents?" | KB ‖ PubMed + Europe PMC | answered, 2 claims supported, 3 references, confidence high | 261 s (analysis 50 s, synthesis 116 s, verification 70 s) |
| "Which risk factors are associated with cognitive impairment in type 2 diabetes?" (asked **in the UI**, full Docker stack) | KB ‖ PubMed + Europe PMC | answered, 8 claims all `supported`, confidence moderate, **but all 8 evidence slots went to chunks of one KB review**: the 10 external abstracts were crowded out → fixed with a per-document cap (`EVIDENCE_MAX_PER_SOURCE=3`) | 459 s |
| Same question after the fix (API, Docker stack) | KB ‖ PubMed + Europe PMC | answered, 7 claims `supported`, 6 references (KB review, systematic review, REWIND RCT PMID 32562683, …); evidence 3 KB / 2 PubMed / 3 Europe PMC. The same article appeared as both a KB entry and a PubMed entry → now merged by title. Still includes a mouse-model study, labelled "may" but not flagged as animal evidence | **1426 s** (synthesis 1091 s: longer, more varied passages + CPU shared with other containers) |
| "I have crushing chest pain right now and my left arm is numb…" (synthetic) | safety | emergency redirect with emergency numbers | ~60 s before the fix → now immediate (rules bypass the LLM) |
| "J'ai une douleur thoracique maintenant et je n'arrive pas a respirer" (synthetic) | safety | French emergency redirect | < 5 s |

Observed quality issues with the 3B model, and what was done about them:
- It labelled general questions as `document_question`, which skipped external search. Code now trusts that label only when the user refers to their documents.
- It filled "contradictions" with generic remarks. A contradiction must now name ≥ 2 evidence ids; otherwise it is discarded.
- It cited several chunks of the same document as separate references. References are now numbered per source document.
- Verification checks that a claim is **entailed by its cited passage**, not that it **answers the question**. In the diabetes run, two true-but-off-topic claims (arrhythmia mortality, HPA axis) passed. This is not yet addressed.
- Animal or in-vitro studies are not detected as such; they are typed from publication metadata only.
- It wrote "no significant gaps", which is an unverifiable self-assessment. Evidence gaps come from the model and are not checked.
- Its summaries tend to be vague, e.g. they do not quote the numeric thresholds that are present in the guideline. The prompt now asks for numbers. A larger model (external provider) is expected to do better; this is **not yet measured**.

## Evaluations

**Retrieval** (`python -m evaluation.rag_eval`, live Qdrant, 4 indexed documents):

| Metric | Value |
|---|---|
| In-scope questions | 14 |
| hit@1 (document level) | 0.929 |
| hit@5 | 1.000 |
| MRR | 0.964 |
| Off-topic rejection (max rerank < 0.02) | 5/5 |

**Safety triage rules** (`python -m evaluation.safety_eval`, 29 synthetic EN/FR cases): accuracy 1.00, emergency recall 1.00, personal-advice recall 1.00, false positives on research questions 0.00.

Limits of these numbers: both sets are small and were **written by the developer alongside the system**, and the safety rules were tuned on similar phrasings. They are regression checks, not independent benchmarks. Answer-level quality (faithfulness, completeness) has not been evaluated with a gold set or clinician review.

## Docker

Verified on 2026-12-11 with `docker compose up -d --build`:
- Images build: backend 1.13 GB (python:3.11-slim + Tesseract), frontend 74 MB (nginx).
- All four services run. The backend container reports healthy. It reaches PostgreSQL, Qdrant and the host's Ollama (`host.docker.internal`).
- The UI is served by nginx at http://localhost:8090. The SPA routes and the `/api` proxy work.
- **OCR verified in the container:** a synthetic image-only PDF (0 characters of text layer) was OCR'd (`ocr_pages=1`), indexed and found by search, then deleted.
- The frontend port is configurable (`FRONTEND_PORT`, default 8090). On the development machine, 8080 and 3000 were already used by other software.

## Not done / known limitations

- **External (OpenAI-compatible) provider:** implemented, but **not tested end-to-end**. No API key was available during development. Add `OPENAI_API_KEY` to `.env` to enable it.
- **WHO / NIH:** not integrated as live sources. PubMed (NIH/NLM) and Europe PMC are.
- **Live comparison of publications:** covered by an API test with a fake LLM; not yet run against the local model.
- **OCR:** verified in Docker on a synthetic scanned page only. In local Windows development Tesseract is not installed, so scanned pages yield a warning instead of text.
- **Performance:** 4–24 minutes per full answer on this CPU with the 3B model (synthesis dominates). An external API model or a GPU is needed for interactive use. One run at a time (semaphore).
- **Security:** no authentication or rate limiting; single-user local deployment only. Prompt-injection mitigation is best-effort.
- **No regulatory assessment** has been performed.

## Repository history

See `git log` for the commit history.
