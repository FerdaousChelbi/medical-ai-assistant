import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  BookOpenText,
  Clock,
  FileText,
  FlaskConical,
  MessageSquareText,
  ShieldCheck,
  Upload,
} from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Card, CardHeader, EmptyState, ErrorBox, formatDate, formatDuration, Spinner, StatCard } from "../components/ui";
import { api } from "../services/api";

const QUICK = [
  { to: "/assistant", title: "Ask the assistant", text: "Multi-agent, evidence-based answers", icon: MessageSquareText },
  { to: "/knowledge-base", title: "Add documents", text: "Upload PDFs or import open-access articles", icon: Upload },
  { to: "/research", title: "Search literature", text: "PubMed & Europe PMC, compare papers", icon: FlaskConical },
  { to: "/reports", title: "View reports", text: "Structured reports with PDF export", icon: FileText },
];

function statusTone(status: string) {
  return status === "completed" ? "green" : status === "failed" ? "red" : "blue";
}

export default function Dashboard() {
  const { data, isLoading, error } = useQuery({ queryKey: ["dashboard"], queryFn: api.dashboard, refetchInterval: 15000 });
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });

  return (
    <div className="mx-auto max-w-7xl px-6 py-8">
      <div className="mb-8 overflow-hidden rounded-3xl bg-gradient-to-br from-brand-600 via-brand-500 to-teal-500 p-8 text-white shadow-lg shadow-brand-200/60">
        <div className="flex flex-wrap items-center justify-between gap-6">
          <div className="max-w-2xl">
            <Badge className="bg-white/15 text-white ring-1 ring-white/25">
              <ShieldCheck className="h-3 w-3" /> Evidence-first medical AI
            </Badge>
            <h1 className="mt-3 text-3xl font-semibold tracking-tight">Welcome to MedEvidence AI</h1>
            <p className="mt-2 text-sm leading-relaxed text-white/85">
              A research assistant where specialised agents analyse your question, search your knowledge base and the scientific
              literature, verify every claim against its sources and deliver cited, structured answers — with uncertainty made explicit.
            </p>
          </div>
          <Link to="/assistant" className="inline-flex items-center gap-2 rounded-xl bg-white px-5 py-3 text-sm font-semibold text-brand-700 shadow hover:bg-brand-50">
            Start a research question <ArrowRight className="h-4 w-4" />
          </Link>
        </div>
      </div>

      <ErrorBox error={error} />
      {isLoading && <Spinner className="mx-auto h-6 w-6" />}

      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Indexed documents" value={data.knowledge_base.by_status.indexed ?? 0} hint={`${data.knowledge_base.chunks} chunks · ${data.knowledge_base.documents} total`} icon={<BookOpenText className="h-5 w-5" />} />
            <StatCard label="Conversations" value={data.conversations} hint={`${data.runs.total} workflow runs`} icon={<MessageSquareText className="h-5 w-5" />} tone="teal" />
            <StatCard label="Research sessions" value={data.research_sessions} hint="PubMed · Europe PMC" icon={<FlaskConical className="h-5 w-5" />} tone="violet" />
            <StatCard label="Avg. workflow time" value={data.runs.avg_duration_ms ? formatDuration(data.runs.avg_duration_ms) : "—"} hint={`${data.reports} report(s) generated`} icon={<Clock className="h-5 w-5" />} tone="amber" />
          </div>

          <div className="mt-6 grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            {QUICK.map(({ to, title, text, icon: Icon }) => (
              <Link key={to} to={to} className="group rounded-2xl border border-slate-200 bg-white p-4 transition hover:border-brand-300 hover:shadow-sm">
                <Icon className="h-5 w-5 text-brand-600" />
                <p className="mt-2 text-sm font-semibold text-slate-800">{title}</p>
                <p className="text-xs text-slate-500">{text}</p>
              </Link>
            ))}
          </div>

          <div className="mt-6 grid gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader title="Recent research activity" subtitle="Latest multi-agent workflow runs" icon={<Activity className="h-4 w-4" />} />
              {data.recent_runs.length === 0 ? (
                <EmptyState icon={<Activity className="h-5 w-5" />} title="No activity yet" text="Your questions and their workflow results will appear here." />
              ) : (
                <ul className="divide-y divide-slate-100">
                  {data.recent_runs.map((r) => (
                    <li key={r.id}>
                      <Link to={`/assistant/${r.conversation_id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-slate-50">
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-sm text-slate-800">{r.question}</p>
                          <p className="text-[11px] text-slate-500">
                            {formatDate(r.created_at)} · {r.provider} · {r.route ?? "—"} · {formatDuration(r.duration_ms)}
                          </p>
                        </div>
                        <Badge tone={statusTone(r.status)}>{r.status}</Badge>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <div className="space-y-6">
              <Card>
                <CardHeader title="Recent conversations" icon={<MessageSquareText className="h-4 w-4" />} action={<Link to="/history" className="text-xs font-medium text-brand-600">All</Link>} />
                {data.recent_conversations.length === 0 ? (
                  <p className="px-5 py-4 text-xs text-slate-500">No conversations yet.</p>
                ) : (
                  <ul className="divide-y divide-slate-100">
                    {data.recent_conversations.map((c) => (
                      <li key={c.id}>
                        <Link to={`/assistant/${c.id}`} className="block truncate px-5 py-2.5 text-sm text-slate-700 hover:bg-slate-50">{c.title}</Link>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
              <Card>
                <CardHeader title="Recent literature searches" icon={<FlaskConical className="h-4 w-4" />} />
                {data.recent_research.length === 0 ? (
                  <p className="px-5 py-4 text-xs text-slate-500">No searches yet.</p>
                ) : (
                  <ul className="divide-y divide-slate-100">
                    {data.recent_research.map((s) => (
                      <li key={s.id}>
                        <Link to={`/research/${s.id}`} className="flex justify-between gap-2 px-5 py-2.5 text-sm text-slate-700 hover:bg-slate-50">
                          <span className="truncate">{s.query}</span>
                          <span className="shrink-0 text-xs text-slate-400">{s.result_count}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
              {health.data && (
                <Card className="p-4 text-xs text-slate-600">
                  <p className="mb-2 font-semibold text-slate-800">Services</p>
                  <p>Vector store: {health.data.qdrant.points ?? 0} vectors in “{health.data.qdrant.collection}”</p>
                  <p>Local model: {health.data.ollama.model} {health.data.ollama.model_available ? "✓ ready" : "✗ not available"}</p>
                  <p>External LLM: {health.data.external_llm.configured ? health.data.external_llm.model : "not configured"}</p>
                </Card>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
