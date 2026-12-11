import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { BookOpenText, Download, FileUp, Loader2, RefreshCw, Search, Trash2, UploadCloud } from "lucide-react";
import { useRef, useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBox, EVIDENCE_LABELS, formatDate, PageHeader } from "../components/ui";
import { api } from "../services/api";
import type { DocumentItem } from "../types";

const DOC_TYPES = ["guideline", "systematic_review", "review", "article", "rct", "textbook", "fact_sheet", "other"];

function StatusBadge({ d }: { d: DocumentItem }) {
  const map = { indexed: "green", processing: "blue", queued: "slate", failed: "red" } as const;
  return (
    <Badge tone={map[d.status]}>
      {(d.status === "processing" || d.status === "queued") && <Loader2 className="h-3 w-3 animate-spin" />}
      {d.status}
    </Badge>
  );
}

function UploadForm() {
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [drag, setDrag] = useState(false);
  const [meta, setMeta] = useState({ title: "", doc_type: "guideline", year: "", source: "", source_url: "", license: "" });
  const upload = useMutation({
    mutationFn: () => {
      const form = new FormData();
      form.append("file", file!);
      Object.entries(meta).forEach(([k, v]) => v && form.append(k, v));
      return api.uploadDocument(form);
    },
    onSuccess: () => {
      setFile(null);
      setMeta({ ...meta, title: "", year: "", source: "", source_url: "", license: "" });
      qc.invalidateQueries({ queryKey: ["documents"] });
    },
  });
  const [pmcid, setPmcid] = useState("");
  const importer = useMutation({
    mutationFn: () => api.importEuropePmc(pmcid),
    onSuccess: () => {
      setPmcid("");
      qc.invalidateQueries({ queryKey: ["documents"] });
    },
  });
  const input = "w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-sm outline-none focus:border-brand-400";

  return (
    <Card>
      <CardHeader title="Add documents" subtitle="PDF, TXT or Markdown · processed asynchronously" icon={<FileUp className="h-4 w-4" />} />
      <div className="space-y-4 p-5">
        <div
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); setFile(e.dataTransfer.files[0] ?? null); }}
          onClick={() => fileRef.current?.click()}
          className={clsx("flex cursor-pointer flex-col items-center rounded-2xl border-2 border-dashed px-4 py-6 text-center transition", drag ? "border-brand-400 bg-brand-50" : "border-slate-200 hover:border-brand-300")}
        >
          <UploadCloud className="h-7 w-7 text-brand-500" />
          <p className="mt-2 text-sm font-medium text-slate-700">{file ? file.name : "Drop a file or click to browse"}</p>
          <p className="text-xs text-slate-500">{file ? `${(file.size / 1024 / 1024).toFixed(2)} MB` : "Max 25 MB · no identifiable patient data"}</p>
          <input ref={fileRef} type="file" accept=".pdf,.txt,.md" className="hidden" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </div>
        <div className="grid grid-cols-2 gap-3 text-xs text-slate-600">
          <label className="col-span-2">Title<input className={input} value={meta.title} onChange={(e) => setMeta({ ...meta, title: e.target.value })} placeholder="Defaults to the file name" /></label>
          <label>Type<select className={input} value={meta.doc_type} onChange={(e) => setMeta({ ...meta, doc_type: e.target.value })}>{DOC_TYPES.map((t) => <option key={t} value={t}>{EVIDENCE_LABELS[t] ?? t}</option>)}</select></label>
          <label>Year<input className={input} type="number" value={meta.year} onChange={(e) => setMeta({ ...meta, year: e.target.value })} /></label>
          <label>Source<input className={input} value={meta.source} onChange={(e) => setMeta({ ...meta, source: e.target.value })} placeholder="e.g. WHO" /></label>
          <label>Licence<input className={input} value={meta.license} onChange={(e) => setMeta({ ...meta, license: e.target.value })} placeholder="e.g. CC BY 4.0" /></label>
          <label className="col-span-2">Source URL<input className={input} value={meta.source_url} onChange={(e) => setMeta({ ...meta, source_url: e.target.value })} /></label>
        </div>
        <Button className="w-full" disabled={!file} loading={upload.isPending} onClick={() => upload.mutate()}>
          <FileUp className="h-4 w-4" /> Upload & index
        </Button>
        <ErrorBox error={upload.error} />

        <div className="border-t border-slate-100 pt-4">
          <p className="mb-1 text-xs font-semibold text-slate-700">Import open-access article from Europe PMC</p>
          <p className="mb-2 text-[11px] text-slate-500">Only Creative Commons–licensed full texts are accepted. Fetching can take up to a minute.</p>
          <div className="flex gap-2">
            <input className={input} value={pmcid} onChange={(e) => setPmcid(e.target.value)} placeholder="PMCID, e.g. PMC12995957" />
            <Button variant="secondary" disabled={pmcid.trim().length < 4} loading={importer.isPending} onClick={() => importer.mutate()}>
              <Download className="h-4 w-4" />
            </Button>
          </div>
          <div className="mt-2"><ErrorBox error={importer.error} /></div>
        </div>
      </div>
    </Card>
  );
}

function SearchBox() {
  const [q, setQ] = useState("");
  const search = useMutation({ mutationFn: () => api.searchKB(q, 6) });
  return (
    <Card>
      <CardHeader title="Search the knowledge base" subtitle="Hybrid semantic + BM25 search with cross-encoder reranking (no LLM)" icon={<Search className="h-4 w-4" />} />
      <div className="p-5">
        <form onSubmit={(e) => { e.preventDefault(); if (q.trim().length > 1) search.mutate(); }} className="flex gap-2">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. ambulatory blood pressure monitoring in children" className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-brand-400" />
          <Button type="submit" loading={search.isPending}>Search</Button>
        </form>
        <ErrorBox error={search.error} />
        {search.data && (
          <div className="mt-4 space-y-2">
            {search.data.length === 0 && <p className="text-xs text-slate-500">No results.</p>}
            {search.data.map((h) => (
              <div key={h.chunk_id} className="rounded-xl border border-slate-200 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-slate-800">{h.title}</p>
                  <div className="flex gap-1">
                    {h.section && <Badge tone="slate">{h.section.slice(0, 40)}</Badge>}
                    {h.page_start && <Badge tone="slate">p. {h.page_start}</Badge>}
                    <Badge tone={(h.rerank_score ?? 0) > 0.5 ? "green" : (h.rerank_score ?? 0) > 0.02 ? "amber" : "red"}>relevance {(h.rerank_score ?? 0).toFixed(3)}</Badge>
                  </div>
                </div>
                <p className="mt-1.5 line-clamp-4 text-xs leading-relaxed text-slate-600">{h.text}</p>
              </div>
            ))}
          </div>
        )}
      </div>
    </Card>
  );
}

export default function KnowledgeBase() {
  const qc = useQueryClient();
  const docs = useQuery({
    queryKey: ["documents"],
    queryFn: api.documents,
    refetchInterval: (query) => ((query.state.data ?? []).some((d) => d.status === "queued" || d.status === "processing") ? 3000 : false),
  });
  const del = useMutation({ mutationFn: api.deleteDocument, onSuccess: () => qc.invalidateQueries({ queryKey: ["documents"] }) });
  const reindex = useMutation({ mutationFn: api.reindexDocument, onSuccess: () => qc.invalidateQueries({ queryKey: ["documents"] }) });
  const list = docs.data ?? [];
  const chunks = list.reduce((s, d) => s + (d.status === "indexed" ? d.chunk_count : 0), 0);

  return (
    <div className="mx-auto max-w-7xl px-6 py-8">
      <PageHeader title="Medical Knowledge Base" subtitle={`${list.length} document(s) · ${chunks} indexed chunks in Qdrant`} />
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card>
            <CardHeader title="Documents" subtitle="Deleting a document also removes all its vectors" icon={<BookOpenText className="h-4 w-4" />} />
            <ErrorBox error={docs.error || del.error || reindex.error} />
            {docs.isLoading ? (
              <Loader2 className="mx-auto my-8 h-5 w-5 animate-spin text-brand-500" />
            ) : list.length === 0 ? (
              <EmptyState icon={<BookOpenText className="h-5 w-5" />} title="No documents yet" text="Upload guidelines or reviews, or import open-access articles from Europe PMC." />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="px-5 py-2.5">Document</th>
                      <th className="px-3 py-2.5">Type</th>
                      <th className="px-3 py-2.5">Status</th>
                      <th className="px-3 py-2.5">Chunks</th>
                      <th className="px-3 py-2.5">Added</th>
                      <th className="px-3 py-2.5" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {list.map((d) => (
                      <tr key={d.id} className="align-top">
                        <td className="max-w-xs px-5 py-3">
                          <p className="line-clamp-2 font-medium text-slate-800">{d.title}</p>
                          <p className="mt-0.5 text-[11px] text-slate-500">
                            {[d.source, d.year, d.license].filter(Boolean).join(" · ") || d.filename}
                          </p>
                          {d.source_url && <a href={d.source_url} target="_blank" rel="noreferrer noopener" className="text-[11px] text-brand-600 hover:underline">Original source</a>}
                          {d.error && <p className={clsx("mt-1 text-[11px]", d.status === "failed" ? "text-rose-600" : "text-amber-600")}>{d.error}</p>}
                        </td>
                        <td className="px-3 py-3"><Badge tone="blue">{EVIDENCE_LABELS[d.doc_type] ?? d.doc_type}</Badge></td>
                        <td className="px-3 py-3"><StatusBadge d={d} /></td>
                        <td className="px-3 py-3 text-xs text-slate-600">{d.chunk_count}{d.ocr_pages ? ` (${d.ocr_pages} OCR p.)` : ""}</td>
                        <td className="px-3 py-3 text-xs text-slate-500">{formatDate(d.created_at)}</td>
                        <td className="px-3 py-3">
                          <div className="flex gap-1">
                            <button title="Re-index" disabled={d.status === "queued" || d.status === "processing"} onClick={() => reindex.mutate(d.id)} className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30">
                              <RefreshCw className="h-4 w-4" />
                            </button>
                            <button title="Delete" onClick={() => { if (confirm(`Delete “${d.title}” and its vectors?`)) del.mutate(d.id); }} className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-50">
                              <Trash2 className="h-4 w-4" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
          <SearchBox />
        </div>
        <UploadForm />
      </div>
    </div>
  );
}
