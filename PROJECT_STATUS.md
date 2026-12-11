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
| A question is answered from the UI | ✅ Verified | Live UI runs (see below) |
| RAG retrieves relevant evidence | ✅ Verified | Retrieval evaluation (below) + live runs |
| LangGraph workflow executes | ✅ Verified | 11 routing tests + live runs with parallel RAG/Research |
| External research returns real metadata | ✅ Verified | Live PubMed + Europe PMC searches (e.g. PMIDs 34449189, 36027570, 36434426) |
| Verification runs | ✅ Verified | Live run: 2/2 claims `supported`; tests for unsupported, fabricated-citation and model-failure cases |
| Citations are traceable | ✅ Verified | References rendered from stored metadata with PMID/PMCID links, KB section; Sources panel shows the cited passage |
| History persists | ✅ Verified | PostgreSQL; conversations reopened in the UI after backend restarts |
| Report exports | ✅ Verified | Live report from a real answer → 2-page PDF (visually checked); API test |
| Tests pass | ✅ Verified | Backend 57/57 (pytest), frontend 4/4 (vitest) |
| `docker compose` starts | see "Docker" below | |

## Live end-to-end runs (local model, CPU)

| Question | Route | Result | Time |
|---|---|---|---|
| "What blood pressure thresholds are used to define hypertension in children and adolescents?" | KB ‖ PubMed + Europe PMC | answered, 2 claims supported, 3 references, confidence high | 261 s (analysis 50 s, synthesis 116 s, verification 70 s) |
| "I have crushing chest pain right now and my left arm is numb…" (synthetic) | safety | emergency redirect with emergency numbers | ~60 s before the fix → now immediate (rules bypass the LLM) |
| "J'ai une douleur thoracique maintenant et je n'arrive pas a respirer" (synthetic) | safety | French emergency redirect | < 5 s |

Observed quality issues with the 3B model, and what was done about them:
- It labelled general questions as `document_question`, which skipped external search. Code now trusts that label only when the user refers to their documents.
- It filled "contradictions" with generic remarks. A contradiction must now name ≥ 2 evidence ids; otherwise it is discarded.
- It cited several chunks of the same document as separate references. References are now numbered per source document.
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

_To be completed after the image build/run verification._

## Not done / known limitations

- **External (OpenAI-compatible) provider:** implemented, but **not tested end-to-end**. No API key was available during development. Add `OPENAI_API_KEY` to `.env` to enable it.
- **WHO / NIH:** not integrated as live sources. PubMed (NIH/NLM) and Europe PMC are.
- **Live comparison of publications:** covered by an API test with a fake LLM; not yet run against the local model.
- **OCR:** code path implemented (PyMuPDF + Tesseract). It is not exercised on a real scanned PDF on Windows, where Tesseract is not installed; the Docker image includes it.
- **Performance:** 3–5 minutes per full answer on this CPU. One run at a time (semaphore).
- **Security:** no authentication or rate limiting; single-user local deployment only. Prompt-injection mitigation is best-effort.
- **No regulatory assessment** has been performed.

## Repository history

See `git log` for the commit history.
