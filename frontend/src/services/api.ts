import type {
  ChatOptions,
  ChatStartResponse,
  Comparison,
  Conversation,
  ConversationSummary,
  Dashboard,
  DocumentItem,
  Health,
  KBHit,
  Message,
  Report,
  ReportSummary,
  ResearchSession,
  ResearchSessionSummary,
  Run,
  RunEvent,
  SettingsInfo,
} from "../types";

const BASE = "/api";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: init?.body instanceof FormData ? init.headers : { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

const json = (body: unknown) => JSON.stringify(body);

export const api = {
  health: () => request<Health>("/health"),
  settings: () => request<SettingsInfo>("/settings"),
  dashboard: () => request<Dashboard>("/dashboard"),

  // Chat
  startChat: (question: string, conversationId: string | null, provider: string, options: ChatOptions) =>
    request<ChatStartResponse>("/chat", {
      method: "POST",
      body: json({ question, conversation_id: conversationId, provider, options }),
    }),
  run: (id: string) => request<Run>(`/runs/${id}`),
  conversations: () => request<ConversationSummary[]>("/conversations"),
  conversation: (id: string) => request<Conversation>(`/conversations/${id}`),
  renameConversation: (id: string, title: string) =>
    request<ConversationSummary>(`/conversations/${id}`, { method: "PATCH", body: json({ title }) }),
  deleteConversation: (id: string) => request<void>(`/conversations/${id}`, { method: "DELETE" }),
  message: (id: string) => request<Message>(`/messages/${id}`),

  // Knowledge base
  documents: () => request<DocumentItem[]>("/documents"),
  uploadDocument: (form: FormData) => request<DocumentItem>("/documents", { method: "POST", body: form }),
  importEuropePmc: (pmcid: string) =>
    request<DocumentItem>("/documents/import/europepmc", { method: "POST", body: json({ pmcid }) }),
  deleteDocument: (id: string) => request<void>(`/documents/${id}`, { method: "DELETE" }),
  reindexDocument: (id: string) => request<DocumentItem>(`/documents/${id}/reindex`, { method: "POST" }),
  searchKB: (query: string, topK = 8) =>
    request<KBHit[]>("/documents/search", { method: "POST", body: json({ query, top_k: topK }) }),

  // Research
  research: (query: string, maxResults: number, yearFrom: number | null) =>
    request<ResearchSession>("/research/search", {
      method: "POST",
      body: json({ query, max_results: maxResults, year_from: yearFrom }),
    }),
  researchSessions: () => request<ResearchSessionSummary[]>("/research/sessions"),
  researchSession: (id: string) => request<ResearchSession>(`/research/sessions/${id}`),
  compare: (sessionId: string, keys: string[], provider: string) =>
    request<Comparison>(`/research/sessions/${sessionId}/compare`, { method: "POST", body: json({ keys, provider }) }),

  // Reports
  createReport: (messageId: string) => request<Report>("/reports", { method: "POST", body: json({ message_id: messageId }) }),
  reports: () => request<ReportSummary[]>("/reports"),
  report: (id: string) => request<Report>(`/reports/${id}`),
  deleteReport: (id: string) => request<void>(`/reports/${id}`, { method: "DELETE" }),
  reportPdfUrl: (id: string) => `${BASE}/reports/${id}/pdf`,
};

/** Subscribe to the Server-Sent Events stream of a workflow run. Returns an unsubscribe function. */
export function subscribeRunEvents(runId: string, onEvent: (e: RunEvent) => void, onDone: () => void): () => void {
  const source = new EventSource(`${BASE}/runs/${runId}/events`);
  let finished = false;
  const handler = (msg: MessageEvent) => {
    try {
      const event = JSON.parse(msg.data) as RunEvent;
      onEvent(event);
      if (event.type === "run_completed" || event.type === "run_failed") {
        finished = true;
        source.close();
        onDone();
      }
    } catch {
      /* ignore malformed event */
    }
  };
  const types = ["node_started", "node_completed", "node_failed", "decision", "run_queued", "run_started", "run_completed", "run_failed", "error"];
  types.forEach((t) => source.addEventListener(t, handler as EventListener));
  source.onerror = () => {
    // The server closes the stream when the run ends; EventSource would reconnect forever.
    if (!finished) {
      source.close();
      onDone();
    }
  };
  return () => source.close();
}
