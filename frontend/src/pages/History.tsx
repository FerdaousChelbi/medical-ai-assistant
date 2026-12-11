import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, History as HistoryIcon, MessageSquareText, Pencil, Search, Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Card, EmptyState, ErrorBox, formatDate, PageHeader, Spinner } from "../components/ui";
import { api } from "../services/api";

export default function History() {
  const qc = useQueryClient();
  const [filter, setFilter] = useState("");
  const [editing, setEditing] = useState<{ id: string; title: string } | null>(null);
  const convs = useQuery({ queryKey: ["conversations"], queryFn: api.conversations });
  const del = useMutation({ mutationFn: api.deleteConversation, onSuccess: () => qc.invalidateQueries({ queryKey: ["conversations"] }) });
  const rename = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => api.renameConversation(id, title),
    onSuccess: () => {
      setEditing(null);
      qc.invalidateQueries({ queryKey: ["conversations"] });
    },
  });
  const list = useMemo(
    () => (convs.data ?? []).filter((c) => c.title.toLowerCase().includes(filter.toLowerCase())),
    [convs.data, filter],
  );

  return (
    <div className="mx-auto max-w-4xl px-6 py-8">
      <PageHeader title="Conversation History" subtitle="All conversations are stored in PostgreSQL with their answers, evidence and workflow traces" />
      <div className="relative mb-4">
        <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
        <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter conversations…" className="w-full rounded-xl border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm outline-none focus:border-brand-400" />
      </div>
      <ErrorBox error={convs.error || del.error || rename.error} />
      <Card>
        {convs.isLoading ? (
          <Spinner className="mx-auto my-8 h-5 w-5" />
        ) : list.length === 0 ? (
          <EmptyState icon={<HistoryIcon className="h-5 w-5" />} title="No conversations" text="Questions you ask the assistant are saved here." />
        ) : (
          <ul className="divide-y divide-slate-100">
            {list.map((c) => (
              <li key={c.id} className="flex items-center gap-3 px-5 py-3">
                <MessageSquareText className="h-4 w-4 shrink-0 text-brand-500" />
                <div className="min-w-0 flex-1">
                  {editing?.id === c.id ? (
                    <form onSubmit={(e) => { e.preventDefault(); rename.mutate(editing); }} className="flex gap-1">
                      <input autoFocus value={editing.title} onChange={(e) => setEditing({ ...editing, title: e.target.value })} className="flex-1 rounded-lg border border-slate-200 px-2 py-1 text-sm" />
                      <button type="submit" className="p-1 text-emerald-600"><Check className="h-4 w-4" /></button>
                      <button type="button" onClick={() => setEditing(null)} className="p-1 text-slate-400"><X className="h-4 w-4" /></button>
                    </form>
                  ) : (
                    <Link to={`/assistant/${c.id}`} className="block truncate text-sm font-medium text-slate-800 hover:text-brand-700">{c.title}</Link>
                  )}
                  <p className="text-[11px] text-slate-500">{c.message_count} message(s) · updated {formatDate(c.updated_at)}</p>
                </div>
                <button title="Rename" onClick={() => setEditing({ id: c.id, title: c.title })} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100"><Pencil className="h-4 w-4" /></button>
                <button title="Delete" onClick={() => { if (confirm("Delete this conversation and its answers?")) del.mutate(c.id); }} className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-50"><Trash2 className="h-4 w-4" /></button>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
