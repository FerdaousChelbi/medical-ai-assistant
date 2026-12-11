import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { ChevronDown, ChevronUp, Download, ExternalLink, FlaskConical, GitCompare, History, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBox, EVIDENCE_LABELS, evidenceTone, formatDate, PageHeader, Spinner } from "../components/ui";
import { api } from "../services/api";
import type { Comparison, Publication } from "../types";
import { getDefaultProvider } from "./Assistant";

const pubKey = (p: Publication) => (p.pmid ? `pmid:${p.pmid}` : p.doi ? `doi:${p.doi.toLowerCase()}` : `title:${p.title.toLowerCase().slice(0, 120)}`);

function PublicationCard({ p, selected, onToggle }: { p: Publication; selected: boolean; onToggle: () => void }) {
  const [open, setOpen] = useState(false);
  const qc = useQueryClient();
  const importer = useMutation({ mutationFn: () => api.importEuropePmc(p.pmcid!), onSuccess: () => qc.invalidateQueries({ queryKey: ["documents"] }) });
  return (
    <div className={clsx("rounded-2xl border bg-white p-4 transition", selected ? "border-brand-400 ring-2 ring-brand-100" : "border-slate-200")}>
      <div className="flex gap-3">
        <input type="checkbox" checked={selected} onChange={onToggle} className="mt-1 h-4 w-4 accent-brand-600" aria-label="Select for comparison" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold leading-snug text-slate-900">{p.title}</p>
          <p className="mt-1 text-xs text-slate-500">
            {p.authors.slice(0, 4).join(", ")}{p.authors.length > 4 ? " et al." : ""}{p.journal ? ` · ${p.journal}` : ""}
          </p>
          <div className="mt-2 flex flex-wrap gap-1">
            <Badge tone="blue">{p.source === "pubmed" ? "PubMed" : "Europe PMC"}</Badge>
            <Badge tone={evidenceTone(p.evidence_type)}>{EVIDENCE_LABELS[p.evidence_type] ?? p.evidence_type}</Badge>
            <Badge tone="slate">{p.publication_date ?? p.year ?? "date n/a"}</Badge>
            {p.pmid && <Badge tone="slate">PMID {p.pmid}</Badge>}
            {p.is_open_access && <Badge tone="green">Open access{p.license ? ` · ${p.license}` : ""}</Badge>}
            {!p.abstract && <Badge tone="amber">No abstract</Badge>}
          </div>
          {p.abstract && (
            <div className="mt-2">
              <p className={clsx("text-xs leading-relaxed text-slate-600", !open && "line-clamp-3")}>{p.abstract}</p>
              <button onClick={() => setOpen(!open)} className="mt-1 inline-flex items-center gap-0.5 text-[11px] font-medium text-brand-600">
                {open ? <>Less <ChevronUp className="h-3 w-3" /></> : <>Full abstract <ChevronDown className="h-3 w-3" /></>}
              </button>
            </div>
          )}
          <div className="mt-2 flex flex-wrap items-center gap-3 text-[11px]">
            {p.url && <a href={p.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 font-medium text-brand-600 hover:underline">Original source <ExternalLink className="h-3 w-3" /></a>}
            {p.doi && <a href={`https://doi.org/${p.doi}`} target="_blank" rel="noreferrer noopener" className="text-slate-500 hover:underline">doi:{p.doi}</a>}
            {p.pmcid && p.is_open_access && (
              <button onClick={() => importer.mutate()} disabled={importer.isPending || importer.isSuccess} className="inline-flex items-center gap-1 font-medium text-teal-700 hover:underline disabled:opacity-60">
                <Download className="h-3 w-3" />
                {importer.isPending ? "Importing…" : importer.isSuccess ? "Added to knowledge base" : "Add full text to knowledge base"}
              </button>
            )}
          </div>
          {importer.error && <p className="mt-1 text-[11px] text-rose-600">{(importer.error as Error).message}</p>}
        </div>
      </div>
    </div>
  );
}

function ComparisonView({ c }: { c: Comparison }) {
  return (
    <Card>
      <CardHeader title="Publication comparison" subtitle={c.method} icon={<GitCompare className="h-4 w-4" />} />
      <div className="space-y-4 p-5">
        <p className="text-sm leading-relaxed text-slate-700">{c.summary}</p>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[600px] text-left text-xs">
            <thead>
              <tr className="bg-slate-50 text-slate-600">
                <th className="w-32 px-3 py-2">Aspect</th>
                {c.publications.map((p) => (
                  <th key={p.ref} className="px-3 py-2 align-top">
                    <span className="font-bold text-brand-700">{p.ref}</span> <span className="font-normal">{p.title.slice(0, 70)}{p.title.length > 70 ? "…" : ""} ({p.year ?? "n/a"})</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {c.aspects.map((a) => (
                <tr key={a.aspect} className="align-top">
                  <td className="px-3 py-2 font-semibold text-slate-700">{a.aspect}</td>
                  {c.publications.map((p) => (
                    <td key={p.ref} className="px-3 py-2 text-slate-600">{a.values.find((v) => v.ref.toUpperCase() === p.ref)?.finding ?? "—"}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="grid gap-3 md:grid-cols-2">
          <div className="rounded-xl bg-emerald-50 p-3 text-xs text-emerald-800">
            <p className="mb-1 font-semibold">Agreements</p>
            <ul className="list-disc pl-4">{c.agreements.length ? c.agreements.map((a, i) => <li key={i}>{a}</li>) : <li>None identified</li>}</ul>
          </div>
          <div className="rounded-xl bg-amber-50 p-3 text-xs text-amber-800">
            <p className="mb-1 font-semibold">Disagreements</p>
            <ul className="list-disc pl-4">{c.disagreements.length ? c.disagreements.map((a, i) => <li key={i}>{a}</li>) : <li>None identified</li>}</ul>
          </div>
        </div>
        {c.excluded_without_abstract.length > 0 && <p className="text-[11px] text-slate-500">Excluded (no abstract): {c.excluded_without_abstract.join("; ")}</p>}
        <p className="text-[11px] italic text-slate-400">AI-generated comparison of abstracts ({c.provider}); verify against the full texts before use.</p>
      </div>
    </Card>
  );
}

export default function Research() {
  const { sessionId } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [query, setQuery] = useState("");
  const [maxResults, setMaxResults] = useState(10);
  const [yearFrom, setYearFrom] = useState<string>("");
  const [selected, setSelected] = useState<string[]>([]);

  const session = useQuery({ queryKey: ["research", sessionId], queryFn: () => api.researchSession(sessionId!), enabled: !!sessionId });
  const sessions = useQuery({ queryKey: ["research-sessions"], queryFn: api.researchSessions });
  useEffect(() => setSelected([]), [sessionId]);
  useEffect(() => { if (session.data) setQuery(session.data.query); }, [session.data]);

  const search = useMutation({
    mutationFn: () => api.research(query, maxResults, yearFrom ? Number(yearFrom) : null),
    onSuccess: (s) => {
      qc.setQueryData(["research", s.id], s);
      qc.invalidateQueries({ queryKey: ["research-sessions"] });
      navigate(`/research/${s.id}`);
    },
  });
  const compare = useMutation({
    mutationFn: () => api.compare(sessionId!, selected, getDefaultProvider()),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["research", sessionId] }),
  });

  const data = session.data;
  const toggle = (k: string) => setSelected((s) => (s.includes(k) ? s.filter((x) => x !== k) : s.length >= 5 ? s : [...s, k]));
  const comparison = compare.data ?? data?.comparison ?? null;

  return (
    <div className="mx-auto max-w-7xl px-6 py-8">
      <PageHeader title="Scientific Research" subtitle="Live search of PubMed (NCBI E-utilities) and Europe PMC — real publications and metadata" />
      <Card className="mb-6 p-4">
        <form onSubmit={(e) => { e.preventDefault(); if (query.trim().length >= 3) search.mutate(); }} className="flex flex-wrap gap-2">
          <div className="relative min-w-[260px] flex-1">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. empagliflozin heart failure preserved ejection fraction" className="w-full rounded-xl border border-slate-200 py-2 pl-9 pr-3 text-sm outline-none focus:border-brand-400" />
          </div>
          <input type="number" value={yearFrom} onChange={(e) => setYearFrom(e.target.value)} placeholder="From year" className="w-28 rounded-xl border border-slate-200 px-3 py-2 text-sm" />
          <select value={maxResults} onChange={(e) => setMaxResults(Number(e.target.value))} className="rounded-xl border border-slate-200 px-3 py-2 text-sm">
            {[5, 10, 15, 20].map((n) => <option key={n} value={n}>{n} per source</option>)}
          </select>
          <Button type="submit" loading={search.isPending}>Search</Button>
        </form>
        <div className="mt-2"><ErrorBox error={search.error} /></div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-4">
        <div className="space-y-4 lg:col-span-3">
          {session.isLoading && <Spinner className="mx-auto h-6 w-6" />}
          {!sessionId && !search.isPending && (
            <Card><EmptyState icon={<FlaskConical className="h-5 w-5" />} title="Search the scientific literature" text="Results come directly from official APIs. Select 2–5 publications to compare them." /></Card>
          )}
          {data && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm text-slate-600">
                  <span className="font-semibold text-slate-900">{data.result_count}</span> unique publications for “{data.query}” · sources: {data.sources.join(", ") || "none"}
                </p>
                <Button variant="secondary" disabled={selected.length < 2} loading={compare.isPending} onClick={() => compare.mutate()}>
                  <GitCompare className="h-4 w-4" /> Compare selected ({selected.length})
                </Button>
              </div>
              {Object.keys(data.source_errors ?? {}).length > 0 && <ErrorBox error={`Unavailable source(s): ${Object.keys(data.source_errors).join(", ")}`} />}
              <ErrorBox error={compare.error} />
              {compare.isPending && <p className="text-xs text-slate-500">Comparing abstracts with the language model — this can take a few minutes on a local CPU model…</p>}
              {comparison && <ComparisonView c={comparison} />}
              {data.results.map((p) => <PublicationCard key={pubKey(p)} p={p} selected={selected.includes(pubKey(p))} onToggle={() => toggle(pubKey(p))} />)}
            </>
          )}
        </div>
        <Card className="h-fit">
          <CardHeader title="Search history" icon={<History className="h-4 w-4" />} />
          <ul className="divide-y divide-slate-100">
            {(sessions.data ?? []).map((s) => (
              <li key={s.id}>
                <Link to={`/research/${s.id}`} className={clsx("block px-4 py-2.5 hover:bg-slate-50", s.id === sessionId && "bg-brand-50")}>
                  <p className="truncate text-xs font-medium text-slate-700">{s.query}</p>
                  <p className="text-[10px] text-slate-400">{s.result_count} results · {formatDate(s.created_at)}</p>
                </Link>
              </li>
            ))}
            {sessions.data?.length === 0 && <li className="px-4 py-3 text-xs text-slate-500">No searches yet.</li>}
          </ul>
        </Card>
      </div>
    </div>
  );
}
