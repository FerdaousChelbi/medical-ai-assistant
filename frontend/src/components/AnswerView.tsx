import clsx from "clsx";
import {
  AlertTriangle,
  BookOpenText,
  CheckCircle2,
  ExternalLink,
  FileWarning,
  HelpCircle,
  Info,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { FinalClaim, Reference, StructuredAnswer } from "../types";
import { Badge, EVIDENCE_LABELS, evidenceTone, sourceLabel } from "./ui";

const CONFIDENCE: Record<string, { label: string; tone: "green" | "blue" | "amber" | "slate" }> = {
  high: { label: "High confidence", tone: "green" },
  moderate: { label: "Moderate confidence", tone: "blue" },
  low: { label: "Low confidence", tone: "amber" },
  none: { label: "No conclusion", tone: "slate" },
};

function VerdictIcon({ verdict }: { verdict: FinalClaim["verdict"] }) {
  if (verdict === "supported") return <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" aria-label="supported" />;
  if (verdict === "partially_supported") return <AlertTriangle className="h-3.5 w-3.5 text-amber-500" aria-label="partially supported" />;
  if (verdict === "not_verified") return <HelpCircle className="h-3.5 w-3.5 text-slate-400" aria-label="not verified" />;
  return <XCircle className="h-3.5 w-3.5 text-rose-500" aria-label="unsupported" />;
}

function Section({ title, icon, items, tone }: { title: string; icon: React.ReactNode; items?: string[]; tone: string }) {
  if (!items || items.length === 0) return null;
  return (
    <div className={clsx("rounded-xl border px-3.5 py-2.5", tone)}>
      <p className="mb-1 flex items-center gap-1.5 text-xs font-semibold">
        {icon}
        {title}
      </p>
      <ul className="list-disc space-y-0.5 pl-5 text-xs leading-relaxed">
        {items.map((it, i) => (
          <li key={i}>{it}</li>
        ))}
      </ul>
    </div>
  );
}

export function ReferenceCard({ r, active, onClick }: { r: Reference; active?: boolean; onClick?: () => void }) {
  return (
    <div
      id={`ref-${r.number}`}
      onClick={onClick}
      className={clsx(
        "cursor-pointer rounded-xl border bg-white p-3 transition",
        active ? "border-brand-400 ring-2 ring-brand-100" : "border-slate-200 hover:border-brand-200",
      )}
    >
      <div className="flex items-start gap-2">
        <span className="flex h-5 min-w-5 items-center justify-center rounded-md bg-brand-600 px-1 text-[10px] font-bold text-white">{r.number}</span>
        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold leading-snug text-slate-800">{r.title}</p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            {[r.authors, r.journal, r.year].filter(Boolean).join(" · ")}
            {r.source_type === "kb" && r.section ? ` · § ${r.section}` : ""}
            {r.source_type === "kb" && r.page_start && (r.page_end ?? 0) > 1 ? ` · p. ${r.page_start}${r.page_end && r.page_end !== r.page_start ? `–${r.page_end}` : ""}` : ""}
          </p>
          <div className="mt-1.5 flex flex-wrap gap-1">
            <Badge tone={r.source_type === "kb" ? "violet" : "blue"}>{sourceLabel(r.source_type)}</Badge>
            <Badge tone={evidenceTone(r.evidence_type)}>{EVIDENCE_LABELS[r.evidence_type] ?? r.evidence_type}</Badge>
            <Badge tone="slate">{r.verification_level === "full_text_passage" ? "Full-text passage" : r.verification_level === "abstract" ? "Abstract checked" : "Metadata only"}</Badge>
            {r.is_outdated && <Badge tone="amber">Outdated</Badge>}
            {r.pmid && <Badge tone="slate">PMID {r.pmid}</Badge>}
          </div>
          {active && r.passage && (
            <blockquote className="mt-2 border-l-2 border-brand-200 pl-2 text-[11px] italic leading-relaxed text-slate-600">
              {r.passage}
              {r.passage.length >= 590 ? "…" : ""}
            </blockquote>
          )}
          {r.url && (
            <a href={r.url} target="_blank" rel="noreferrer noopener" onClick={(e) => e.stopPropagation()} className="mt-1.5 inline-flex items-center gap-1 text-[11px] font-medium text-brand-600 hover:underline">
              Open source <ExternalLink className="h-3 w-3" />
            </a>
          )}
        </div>
      </div>
    </div>
  );
}

export default function AnswerView({
  answer,
  fallback,
  activeRef,
  onCite,
}: {
  answer: StructuredAnswer | null;
  fallback: string;
  activeRef?: number | null;
  onCite?: (n: number) => void;
}) {
  if (!answer || !["answered", "insufficient_evidence"].includes(answer.status)) {
    const tone =
      answer?.status === "safety_redirect"
        ? "border-amber-200 bg-amber-50"
        : answer?.status === "error"
          ? "border-rose-200 bg-rose-50"
          : "border-slate-200 bg-white";
    return (
      <div className={clsx("rounded-2xl border px-4 py-3", tone)}>
        {answer?.status === "safety_redirect" && (
          <p className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-amber-700">
            <ShieldAlert className="h-3.5 w-3.5" /> Safety notice
          </p>
        )}
        {answer?.status === "clarification_needed" && (
          <p className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-brand-700">
            <HelpCircle className="h-3.5 w-3.5" /> Clarification needed
          </p>
        )}
        <div className="prose prose-sm max-w-none prose-p:my-1">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{answer?.markdown || fallback}</ReactMarkdown>
        </div>
      </div>
    );
  }

  const conf = CONFIDENCE[answer.confidence ?? "none"];
  const v = answer.verification;
  return (
    <div className="space-y-3 rounded-2xl border border-slate-200 bg-white px-4 py-4 shadow-sm">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone={answer.status === "answered" ? "teal" : "amber"}>
          {answer.status === "answered" ? "Evidence-based answer" : "Insufficient evidence"}
        </Badge>
        <Badge tone={conf.tone}>{conf.label}</Badge>
        {v && (
          <Badge tone="slate">
            {v.supported} supported · {v.partially_supported} partial{v.unsupported + v.citation_errors > 0 ? ` · ${v.unsupported + v.citation_errors} removed` : ""}
            {v.not_verified ? ` · ${v.not_verified} not verified` : ""}
          </Badge>
        )}
      </div>

      <p className="text-sm leading-relaxed text-slate-800">{answer.summary}</p>

      {answer.claims && answer.claims.length > 0 && (
        <div>
          <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Key findings</p>
          <ul className="space-y-1.5">
            {answer.claims.map((c, i) => (
              <li key={i} className="flex gap-2 text-sm leading-relaxed text-slate-700">
                <span className="mt-1">
                  <VerdictIcon verdict={c.verdict} />
                </span>
                <span>
                  {c.text}{" "}
                  {c.citations.map((n) => (
                    <button
                      key={n}
                      onClick={() => onCite?.(n)}
                      className={clsx(
                        "mx-0.5 inline-flex h-4.5 min-w-4.5 items-center justify-center rounded px-1 align-text-top text-[10px] font-bold transition",
                        activeRef === n ? "bg-brand-600 text-white" : "bg-brand-100 text-brand-700 hover:bg-brand-200",
                      )}
                      title="Show source"
                    >
                      {n}
                    </button>
                  ))}
                  {c.certainty === "uncertain" && <Badge tone="amber" className="ml-1">uncertain</Badge>}
                  {c.verdict === "partially_supported" && <Badge tone="amber" className="ml-1">partially supported</Badge>}
                  {c.verdict === "not_verified" && <Badge tone="slate" className="ml-1">not verified</Badge>}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <Section title="Conflicting evidence" icon={<AlertTriangle className="h-3.5 w-3.5" />} items={answer.contradictions} tone="border-amber-200 bg-amber-50/60 text-amber-800" />
      <Section title="Evidence gaps" icon={<Info className="h-3.5 w-3.5" />} items={answer.evidence_gaps} tone="border-slate-200 bg-slate-50 text-slate-700" />
      <Section title="Removed claims (not supported by the cited sources)" icon={<FileWarning className="h-3.5 w-3.5" />} items={answer.removed_claims} tone="border-rose-200 bg-rose-50/60 text-rose-800 [&_li]:line-through" />
      <Section title="Limitations" icon={<BookOpenText className="h-3.5 w-3.5" />} items={answer.limitations} tone="border-slate-200 bg-slate-50 text-slate-600" />

      {answer.references && answer.references.length > 0 && (
        <p className="text-[11px] text-slate-500">{answer.references.length} reference(s) — open the Sources panel to inspect passages.</p>
      )}
      {answer.disclaimer && <p className="border-t border-slate-100 pt-2 text-[11px] italic text-slate-400">{answer.disclaimer}</p>}
    </div>
  );
}
