// Types mirroring the backend API (app/schemas/api.py, app/schemas/domain.py)

export type Provider = "ollama" | "openai";

export interface Reference {
  number: number;
  ref: string;
  title: string;
  source_type: "kb" | "pubmed" | "europepmc";
  url: string | null;
  year: number | null;
  authors: string;
  journal: string | null;
  pmid: string | null;
  doi: string | null;
  evidence_type: string;
  verification_level: string;
  page_start: number | null;
  page_end: number | null;
  section?: string | null;
  passage: string;
  is_outdated: boolean;
}

export type Verdict = "supported" | "partially_supported" | "unsupported" | "citation_error" | "not_verified";

export interface FinalClaim {
  text: string;
  citations: number[];
  certainty: "established" | "probable" | "uncertain";
  verdict: Verdict;
}

export type AnswerStatus = "answered" | "insufficient_evidence" | "safety_redirect" | "clarification_needed" | "error";

export interface StructuredAnswer {
  status: AnswerStatus;
  summary: string;
  claims?: FinalClaim[];
  removed_claims?: string[];
  contradictions?: string[];
  evidence_gaps?: string[];
  limitations?: string[];
  references?: Reference[];
  confidence?: "high" | "moderate" | "low" | "none";
  warnings?: string[];
  markdown?: string;
  disclaimer?: string;
  analysis?: Record<string, unknown> | null;
  verification?: {
    supported: number;
    partially_supported: number;
    unsupported: number;
    citation_errors: number;
    not_verified: number;
    method: string;
    contradictions: string[];
  } | null;
  assessment?: { relevant_count: number; total_count: number; sufficient: boolean; notes: string[] } | null;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  structured: StructuredAnswer | null;
  run_id: string | null;
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: Message[];
}

export interface ChatOptions {
  use_external: boolean;
  document_ids: string[];
  doc_types: string[];
  year_from: number | null;
}

export interface ChatStartResponse {
  conversation_id: string;
  run_id: string;
  user_message_id: string;
  provider: string;
  model: string;
}

export interface AgentStep {
  node: string;
  agent: string;
  status: string;
  attempt: number;
  started_at: string;
  duration_ms: number | null;
  summary: Record<string, unknown>;
  error: string | null;
}

export interface EvidenceRow {
  ref: string;
  source_type: string;
  title: string;
  url: string | null;
  year: number | null;
  evidence_type: string;
  passage: string;
  score: number | null;
  verification_level: string;
  pmid: string | null;
  doi: string | null;
  document_id: string | null;
  data: Record<string, unknown>;
}

export interface Run {
  id: string;
  conversation_id: string;
  question: string;
  status: string;
  llm_provider: string;
  llm_model: string;
  route: string | null;
  duration_ms: number | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  steps: AgentStep[];
  evidence: EvidenceRow[];
}

export interface RunEvent {
  seq?: number;
  ts?: string;
  type: string;
  node?: string;
  agent?: string;
  status?: string;
  duration_ms?: number;
  summary?: Record<string, unknown>;
  error?: string | null;
  decision?: string;
  reason?: string;
  plan?: string[];
  message_id?: string;
  replayed?: boolean;
}

export interface DocumentItem {
  id: string;
  title: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  source: string | null;
  source_url: string | null;
  doc_type: string;
  year: number | null;
  license: string | null;
  status: "queued" | "processing" | "indexed" | "failed";
  page_count: number | null;
  chunk_count: number;
  ocr_pages: number;
  error: string | null;
  created_at: string;
  indexed_at: string | null;
}

export interface KBHit {
  chunk_id: string | null;
  document_id: string | null;
  title: string;
  section: string | null;
  page_start: number | null;
  page_end: number | null;
  text: string;
  retrieval_score: number | null;
  rerank_score: number | null;
  doc_type: string;
}

export interface Publication {
  source: "pubmed" | "europepmc";
  title: string;
  abstract: string;
  authors: string[];
  journal: string | null;
  year: number | null;
  publication_date: string | null;
  pmid: string | null;
  pmcid: string | null;
  doi: string | null;
  url: string | null;
  publication_types: string[];
  evidence_type: string;
  is_open_access: boolean;
  license: string | null;
}

export interface Comparison {
  publications: { ref: string; key: string; title: string; year: number | null; url: string | null; evidence_type: string; journal: string | null }[];
  aspects: { aspect: string; values: { ref: string; finding: string }[] }[];
  agreements: string[];
  disagreements: string[];
  summary: string;
  excluded_without_abstract: string[];
  provider: string;
  method: string;
}

export interface ResearchSession {
  id: string;
  query: string;
  sources: string[];
  result_count: number;
  results: Publication[];
  comparison: Comparison | null;
  created_at: string;
  source_errors: Record<string, string>;
}

export interface ResearchSessionSummary {
  id: string;
  query: string;
  result_count: number;
  created_at: string;
}

export interface ReportSummary {
  id: string;
  title: string;
  conversation_id: string | null;
  created_at: string;
}

export interface Report extends ReportSummary {
  message_id: string | null;
  markdown: string;
}

export interface Health {
  status: string;
  database: { reachable: boolean; error?: string };
  qdrant: { reachable: boolean; collection?: string; collection_exists?: boolean; points?: number; error?: string };
  ollama: { reachable: boolean; model: string; model_available: boolean; models?: string[]; error?: string };
  external_llm: { configured: boolean; model: string | null; base_url: string | null };
}

export interface SettingsInfo {
  default_provider: Provider;
  providers: Record<Provider, { available: boolean; model: string; base_url: string; num_ctx?: number }>;
  embedding_model: string;
  sparse_model: string;
  reranker_model: string;
  workflow: Record<string, number>;
  uploads: { max_upload_mb: number; allowed: string[]; ocr_enabled: boolean };
  prompt_version: string;
  external_sources: string[];
}

export interface Dashboard {
  knowledge_base: { documents: number; by_status: Record<string, number>; chunks: number };
  conversations: number;
  reports: number;
  research_sessions: number;
  runs: { by_status: Record<string, number>; total: number; avg_duration_ms: number | null };
  recent_conversations: { id: string; title: string; updated_at: string }[];
  recent_runs: { id: string; conversation_id: string; question: string; status: string; route: string | null; duration_ms: number | null; provider: string; created_at: string }[];
  recent_research: { id: string; query: string; result_count: number; created_at: string }[];
}
