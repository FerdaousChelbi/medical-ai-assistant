import clsx from "clsx";
import {
  AlertTriangle,
  ArrowDown,
  BookOpenText,
  Brain,
  CheckCircle2,
  CircleDashed,
  FlaskConical,
  GitBranch,
  Loader2,
  ScanSearch,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import type { ReactNode } from "react";
import { type AgentKey, type AgentStatus, NODE_LABELS, type WorkflowView } from "../hooks/useRunWorkflow";
import { formatDuration } from "./ui";

const AGENTS: Record<AgentKey, { name: string; role: string; icon: ReactNode }> = {
  supervisor: { name: "Supervisor", role: "Routing, merge & control", icon: <GitBranch className="h-4 w-4" /> },
  analysis: { name: "Information Analysis", role: "Intent, safety, queries", icon: <Brain className="h-4 w-4" /> },
  rag: { name: "Medical RAG", role: "Knowledge base search", icon: <BookOpenText className="h-4 w-4" /> },
  research: { name: "Medical Research", role: "PubMed · Europe PMC", icon: <FlaskConical className="h-4 w-4" /> },
  verification: { name: "Verification", role: "Evidence & claim checks", icon: <ShieldCheck className="h-4 w-4" /> },
  synthesis: { name: "Synthesis", role: "Cited structured answer", icon: <ScanSearch className="h-4 w-4" /> },
};

function StatusIcon({ status }: { status: AgentStatus }) {
  switch (status) {
    case "running":
      return <Loader2 className="h-4 w-4 animate-spin text-brand-600" />;
    case "completed":
      return <CheckCircle2 className="h-4 w-4 text-emerald-500" />;
    case "failed":
      return <XCircle className="h-4 w-4 text-rose-500" />;
    case "skipped":
      return <CircleDashed className="h-4 w-4 text-slate-300" />;
    default:
      return <CircleDashed className="h-4 w-4 text-slate-300" />;
  }
}

function AgentNode({ k, view, compact }: { k: AgentKey; view: WorkflowView; compact?: boolean }) {
  const agent = view.agents[k];
  const meta = AGENTS[k];
  return (
    <div
      className={clsx(
        "relative flex-1 rounded-xl border bg-white px-3 py-2.5 transition",
        agent.status === "running" && "agent-running border-brand-300 bg-brand-50/60",
        agent.status === "completed" && "border-emerald-200",
        agent.status === "failed" && "border-rose-200 bg-rose-50/50",
        (agent.status === "idle" || agent.status === "skipped") && "border-slate-200",
        agent.status === "skipped" && "opacity-60",
      )}
    >
      <div className="flex items-center gap-2">
        <div
          className={clsx(
            "flex h-7 w-7 shrink-0 items-center justify-center rounded-lg",
            agent.status === "running" ? "bg-brand-600 text-white" : "bg-brand-50 text-brand-600",
          )}
        >
          {meta.icon}
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs font-semibold text-slate-800">{meta.name}</p>
          {!compact && <p className="truncate text-[10px] text-slate-500">{meta.role}</p>}
        </div>
        <StatusIcon status={agent.status} />
      </div>
      <div className="mt-1.5 flex items-center justify-between text-[10px] text-slate-500">
        <span className="capitalize">{agent.status === "idle" ? "waiting" : agent.status}</span>
        {agent.duration_ms > 0 && <span>{formatDuration(agent.duration_ms)}</span>}
      </div>
    </div>
  );
}

const Arrow = () => (
  <div className="flex justify-center py-1 text-slate-300">
    <ArrowDown className="h-4 w-4" />
  </div>
);

function summaryText(node: string, s: Record<string, unknown> | undefined): string {
  if (!s) return "";
  const v = (key: string) => s[key];
  switch (node) {
    case "analysis":
      return `intent: ${v("intent")} · safety: ${v("safety")} · query: “${String(v("english_query") ?? "").slice(0, 90)}”`;
    case "supervisor":
      return `${v("reason")}`;
    case "rag_agent":
      return `${v("passages_found")} passages from ${v("documents")} document(s)`;
    case "research_agent": {
      const per = (v("per_source") as Record<string, number>) ?? {};
      const errs = Object.keys((v("source_errors") as Record<string, string>) ?? {});
      return `${v("publications_with_abstract")} publications with abstract (PubMed ${per.pubmed ?? 0}, Europe PMC ${per.europepmc ?? 0})${errs.length ? ` · unavailable: ${errs.join(", ")}` : ""}`;
    }
    case "merge_evidence":
      return `${v("unique")} unique → ${v("selected")} selected after reranking`;
    case "evidence_assessment":
      return `${v("relevant_count")}/${v("total_count")} relevant · ${v("reason")}`;
    case "query_refinement":
      return `Broadened search (${v("changes")})`;
    case "synthesis":
      return `${v("claims")} claims drafted${Number(v("revision")) > 0 ? " (revision)" : ""}`;
    case "claim_verification":
      return `${v("supported")} supported · ${v("partially_supported")} partial · ${v("unsupported")} unsupported · ${v("citation_errors")} citation errors`;
    case "finalize":
      return `status: ${v("status")} · ${v("references")} references · confidence: ${v("confidence")}`;
    case "safety_response":
      return `Safety redirect (${v("category")}) — retrieval skipped`;
    case "clarification":
      return "Asked the user for clarification";
    default:
      return "";
  }
}

export default function WorkflowGraph({ view, compact = false }: { view: WorkflowView; compact?: boolean }) {
  return (
    <div className="space-y-4">
      <div>
        <AgentNode k="supervisor" view={view} compact={compact} />
        <div className="mx-auto h-3 w-px border-l border-dashed border-brand-200" />
        <div className="rounded-2xl border border-dashed border-brand-200 bg-brand-50/30 p-2.5">
          <AgentNode k="analysis" view={view} compact={compact} />
          <Arrow />
          <div className="flex gap-2">
            <AgentNode k="rag" view={view} compact={compact} />
            <AgentNode k="research" view={view} compact={compact} />
          </div>
          <Arrow />
          <AgentNode k="verification" view={view} compact={compact} />
          <Arrow />
          <AgentNode k="synthesis" view={view} compact={compact} />
        </div>
      </div>

      {view.steps.length > 0 && (
        <div>
          <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Execution timeline</p>
          <ol className="space-y-1.5">
            {view.steps.map((s) => (
              <li key={s.key} className="flex gap-2 rounded-lg bg-slate-50 px-2.5 py-1.5">
                <div className="pt-0.5">
                  {s.status === "running" ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-brand-600" />
                  ) : s.status === "completed" ? (
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
                  ) : (
                    <AlertTriangle className="h-3.5 w-3.5 text-rose-500" />
                  )}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex justify-between gap-2 text-xs">
                    <span className="font-medium text-slate-700">{NODE_LABELS[s.node] ?? s.node}</span>
                    <span className="shrink-0 text-slate-400">{s.duration_ms != null ? formatDuration(s.duration_ms) : "…"}</span>
                  </div>
                  {s.status !== "running" && (
                    <p className="mt-0.5 break-words text-[11px] leading-snug text-slate-500">
                      {s.error ? <span className="text-rose-600">{s.error}</span> : summaryText(s.node, s.summary)}
                    </p>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}

      {view.decisions.length > 0 && (
        <div>
          <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Supervisor decisions</p>
          <ul className="space-y-1">
            {view.decisions.map((d, i) => (
              <li key={i} className="flex items-start gap-2 text-[11px] text-slate-600">
                <GitBranch className="mt-0.5 h-3 w-3 shrink-0 text-brand-500" />
                <span>
                  <span className="font-semibold text-slate-700">{d.decision}</span> — {d.reason}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {(view.runStatus === "completed" || view.runStatus === "failed") && (
        <div
          className={clsx(
            "rounded-xl px-3 py-2 text-xs font-medium",
            view.runStatus === "completed" ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700",
          )}
        >
          Workflow {view.runStatus} {view.totalMs != null && `in ${formatDuration(view.totalMs)}`}
        </div>
      )}
    </div>
  );
}
