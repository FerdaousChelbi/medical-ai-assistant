import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  BookOpenText,
  FileText,
  Filter,
  FlaskConical,
  Loader2,
  MessageSquarePlus,
  Send,
  Sparkles,
  Workflow,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import AnswerView, { ReferenceCard } from "../components/AnswerView";
import { Badge, Button, Card, EmptyState, ErrorBox, formatDuration } from "../components/ui";
import WorkflowGraph from "../components/WorkflowGraph";
import { NODE_LABELS, useRunWorkflow } from "../hooks/useRunWorkflow";
import { api } from "../services/api";
import type { ChatOptions, Message, Provider } from "../types";

const EXAMPLES = [
  "What blood pressure thresholds define hypertension in children and adolescents?",
  "What is the evidence for SGLT2 inhibitors in heart failure with preserved ejection fraction?",
  "Which risk factors are associated with cognitive impairment in type 2 diabetes?",
  "Quels sont les facteurs de risque de déclin cognitif chez les patients diabétiques de type 2 ?",
];

export function getDefaultProvider(): Provider {
  try {
    return (localStorage.getItem("medai.provider") as Provider) || "ollama";
  } catch {
    return "ollama";
  }
}

function UserBubble({ m }: { m: Message }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[85%] rounded-2xl rounded-tr-sm bg-brand-600 px-4 py-2.5 text-sm text-white shadow-sm">{m.content}</div>
    </div>
  );
}

export default function Assistant() {
  const { conversationId } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [question, setQuestion] = useState("");
  const [provider, setProvider] = useState<Provider>(getDefaultProvider);
  const [options, setOptions] = useState<ChatOptions>({ use_external: true, document_ids: [], doc_types: [], year_from: null });
  const [showFilters, setShowFilters] = useState(false);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [selectedMessageId, setSelectedMessageId] = useState<string | null>(null);
  const [panel, setPanel] = useState<"workflow" | "sources">("workflow");
  const [activeRef, setActiveRef] = useState<number | null>(null);
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const documents = useQuery({ queryKey: ["documents"], queryFn: api.documents });
  const conversation = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => api.conversation(conversationId!),
    enabled: !!conversationId,
  });

  const messages = conversation.data?.messages ?? [];
  const assistantMessages = messages.filter((m) => m.role === "assistant");
  const selectedMessage =
    assistantMessages.find((m) => m.id === selectedMessageId) ?? assistantMessages[assistantMessages.length - 1] ?? null;

  // Workflow shown: the active run, otherwise the run of the selected answer (replayed from the DB).
  const shownRunId = activeRunId ?? selectedMessage?.run_id ?? null;
  const workflow = useRunWorkflow(shownRunId, () => {
    if (activeRunId) {
      setActiveRunId(null);
      setPendingQuestion(null);
      setSelectedMessageId(null);
      qc.invalidateQueries({ queryKey: ["conversation", conversationId] });
      qc.invalidateQueries({ queryKey: ["conversations"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    }
  });

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, pendingQuestion, workflow.steps.length]);

  useEffect(() => {
    setActiveRef(null);
  }, [selectedMessage?.id]);

  const send = useMutation({
    mutationFn: (q: string) => api.startChat(q, conversationId ?? null, provider, options),
    onSuccess: (res, q) => {
      setPendingQuestion(q);
      setQuestion("");
      setActiveRunId(res.run_id);
      setPanel("workflow");
      if (res.conversation_id !== conversationId) navigate(`/assistant/${res.conversation_id}`, { replace: !!conversationId });
      else qc.invalidateQueries({ queryKey: ["conversation", conversationId] });
    },
  });

  const report = useMutation({
    mutationFn: (messageId: string) => api.createReport(messageId),
    onSuccess: (r) => navigate(`/reports/${r.id}`),
  });

  const busy = send.isPending || !!activeRunId;
  const currentStep = [...workflow.steps].reverse().find((s) => s.status === "running");
  const references = selectedMessage?.structured?.references ?? [];
  const indexedDocs = useMemo(() => (documents.data ?? []).filter((d) => d.status === "indexed"), [documents.data]);
  const openaiAvailable = settings.data?.providers.openai.available ?? false;

  const submit = () => {
    const q = question.trim();
    if (q && !busy) send.mutate(q);
  };

  const cite = (n: number) => {
    setActiveRef(n);
    setPanel("sources");
    setTimeout(() => document.getElementById(`ref-${n}`)?.scrollIntoView({ behavior: "smooth", block: "center" }), 50);
  };

  return (
    <div className="flex h-full min-h-0">
      {/* Chat column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center justify-between border-b border-slate-200 bg-white px-6 py-3">
          <div className="min-w-0">
            <h1 className="truncate text-base font-semibold text-slate-900">{conversation.data?.title ?? "Medical AI Assistant"}</h1>
            <p className="text-xs text-slate-500">Evidence-based answers from your knowledge base, PubMed and Europe PMC</p>
          </div>
          <Button variant="secondary" onClick={() => navigate("/assistant")} disabled={busy}>
            <MessageSquarePlus className="h-4 w-4" /> New chat
          </Button>
        </div>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-6 py-6 scroll-thin">
          {!conversationId && !pendingQuestion && (
            <div className="mx-auto max-w-2xl pt-6">
              <div className="mb-6 text-center">
                <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-500 to-teal-500 text-white">
                  <Sparkles className="h-6 w-6" />
                </div>
                <h2 className="text-xl font-semibold text-slate-900">Ask a medical or scientific question</h2>
                <p className="mt-1 text-sm text-slate-500">
                  Six cooperating agents analyse your question, search the evidence, verify every claim and cite their sources.
                </p>
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                {EXAMPLES.map((e) => (
                  <button key={e} onClick={() => setQuestion(e)} className="rounded-xl border border-slate-200 bg-white p-3 text-left text-xs text-slate-600 transition hover:border-brand-300 hover:bg-brand-50/40">
                    {e}
                  </button>
                ))}
              </div>
              <p className="mt-6 rounded-xl bg-amber-50 px-4 py-3 text-xs text-amber-800">
                For healthcare professionals and researchers. This tool does not diagnose, prescribe or replace clinical judgement. Do not enter identifiable patient data.
              </p>
            </div>
          )}

          {conversation.isLoading && <Loader2 className="mx-auto h-5 w-5 animate-spin text-brand-500" />}
          <ErrorBox error={conversation.error} />

          {messages.map((m) =>
            m.role === "user" ? (
              <UserBubble key={m.id} m={m} />
            ) : (
              <div
                key={m.id}
                onClick={() => setSelectedMessageId(m.id)}
                className={clsx("max-w-[92%] rounded-2xl transition", selectedMessage?.id === m.id && assistantMessages.length > 1 && "ring-2 ring-brand-100")}
              >
                <AnswerView answer={m.structured} fallback={m.content} activeRef={selectedMessage?.id === m.id ? activeRef : null} onCite={(n) => { setSelectedMessageId(m.id); cite(n); }} />
                {m.structured && ["answered", "insufficient_evidence"].includes(m.structured.status) && (
                  <div className="mt-1.5 flex gap-2 pl-1">
                    <button onClick={(e) => { e.stopPropagation(); report.mutate(m.id); }} disabled={report.isPending} className="inline-flex items-center gap-1 text-[11px] font-medium text-brand-600 hover:underline disabled:opacity-50">
                      <FileText className="h-3 w-3" /> {report.isPending && report.variables === m.id ? "Generating report…" : "Generate report"}
                    </button>
                    <button onClick={(e) => { e.stopPropagation(); setSelectedMessageId(m.id); setPanel("workflow"); }} className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500 hover:underline">
                      <Workflow className="h-3 w-3" /> View workflow
                    </button>
                  </div>
                )}
              </div>
            ),
          )}

          {activeRunId && (
            <>
              {pendingQuestion && !messages.some((m) => m.role === "user" && m.run_id === activeRunId) && (
                <UserBubble m={{ id: "pending", role: "user", content: pendingQuestion, structured: null, run_id: null, created_at: "" }} />
              )}
              {(
                <div className="max-w-[80%] rounded-2xl border border-brand-100 bg-white px-4 py-3 shadow-sm">
                  <div className="flex items-center gap-2 text-sm text-slate-700">
                    <Loader2 className="h-4 w-4 animate-spin text-brand-600" />
                    {workflow.runStatus === "queued"
                      ? "Waiting for a free worker (another question is being processed)…"
                      : currentStep
                        ? `${NODE_LABELS[currentStep.node] ?? currentStep.node}…`
                        : "Starting the multi-agent workflow…"}
                  </div>
                  <p className="mt-1 text-[11px] text-slate-500">
                    {workflow.steps.filter((s) => s.status !== "running").length} step(s) completed · local CPU models can take a few minutes
                  </p>
                </div>
              )}
            </>
          )}
          <ErrorBox error={send.error || report.error} />
          <div ref={bottomRef} />
        </div>

        {/* Composer */}
        <div className="border-t border-slate-200 bg-white px-6 py-4">
          {showFilters && (
            <div className="mb-3 grid gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs sm:grid-cols-3">
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={options.use_external} onChange={(e) => setOptions({ ...options, use_external: e.target.checked })} className="accent-brand-600" />
                Search PubMed & Europe PMC
              </label>
              <label className="flex items-center gap-2">
                Published from
                <input type="number" min={1950} max={2100} placeholder="any" value={options.year_from ?? ""} onChange={(e) => setOptions({ ...options, year_from: e.target.value ? Number(e.target.value) : null })} className="w-20 rounded-lg border border-slate-200 bg-white px-2 py-1" />
              </label>
              <label className="flex flex-col gap-1 sm:col-span-3">
                Restrict to knowledge-base documents (optional)
                <select multiple value={options.document_ids} onChange={(e) => setOptions({ ...options, document_ids: Array.from(e.target.selectedOptions).map((o) => o.value) })} className="h-20 rounded-lg border border-slate-200 bg-white px-2 py-1">
                  {indexedDocs.map((d) => (
                    <option key={d.id} value={d.id}>{d.title}</option>
                  ))}
                </select>
              </label>
            </div>
          )}
          <div className="flex items-end gap-2">
            <textarea
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  submit();
                }
              }}
              rows={2}
              maxLength={2000}
              placeholder="Ask a medical research question… (Enter to send, Shift+Enter for a new line)"
              className="min-h-[52px] flex-1 resize-none rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm outline-none transition focus:border-brand-400 focus:ring-2 focus:ring-brand-100"
            />
            <Button onClick={submit} loading={send.isPending} disabled={!question.trim() || busy} className="h-[52px] px-4" aria-label="Send">
              <Send className="h-4 w-4" />
            </Button>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
            <select value={provider} onChange={(e) => setProvider(e.target.value as Provider)} className="rounded-lg border border-slate-200 bg-white px-2 py-1">
              <option value="ollama">Local · {settings.data?.providers.ollama.model ?? "Ollama"}</option>
              <option value="openai" disabled={!openaiAvailable}>
                External · {settings.data?.providers.openai.model ?? "API"} {openaiAvailable ? "" : "(not configured)"}
              </option>
            </select>
            <button onClick={() => setShowFilters((s) => !s)} className="inline-flex items-center gap-1 hover:text-brand-600">
              <Filter className="h-3 w-3" /> Search options
            </button>
            {options.document_ids.length > 0 && <Badge tone="violet">{options.document_ids.length} document(s) selected</Badge>}
            {!options.use_external && <Badge tone="amber">External research off</Badge>}
          </div>
        </div>
      </div>

      {/* Right panel */}
      <aside className="hidden w-[380px] shrink-0 flex-col border-l border-slate-200 bg-white xl:flex">
        <div className="flex border-b border-slate-200">
          {(["workflow", "sources"] as const).map((p) => (
            <button key={p} onClick={() => setPanel(p)} className={clsx("flex flex-1 items-center justify-center gap-1.5 py-3 text-xs font-semibold", panel === p ? "border-b-2 border-brand-600 text-brand-700" : "text-slate-500 hover:text-slate-700")}>
              {p === "workflow" ? <Workflow className="h-3.5 w-3.5" /> : <BookOpenText className="h-3.5 w-3.5" />}
              {p === "workflow" ? "Agent workflow" : `Sources${references.length ? ` (${references.length})` : ""}`}
            </button>
          ))}
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-4 scroll-thin">
          {panel === "workflow" ? (
            shownRunId ? (
              <WorkflowGraph view={workflow} />
            ) : (
              <EmptyState icon={<Workflow className="h-5 w-5" />} title="No workflow yet" text="Ask a question to watch the agents collaborate in real time." />
            )
          ) : references.length ? (
            <div className="space-y-2">
              {references.map((r) => (
                <ReferenceCard key={r.number} r={r} active={activeRef === r.number} onClick={() => setActiveRef(activeRef === r.number ? null : r.number)} />
              ))}
            </div>
          ) : (
            <EmptyState icon={<FlaskConical className="h-5 w-5" />} title="No sources" text="Cited references of the selected answer appear here." />
          )}
        </div>
        {workflow.totalMs != null && panel === "workflow" && (
          <Card className="m-3 px-3 py-2 text-[11px] text-slate-500">Total execution time: {formatDuration(workflow.totalMs)}</Card>
        )}
      </aside>
    </div>
  );
}
