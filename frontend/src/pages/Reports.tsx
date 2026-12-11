import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Download, FileText, MessageSquareText, Trash2 } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Button, Card, CardHeader, EmptyState, ErrorBox, formatDate, PageHeader, Spinner } from "../components/ui";
import { api } from "../services/api";

export default function Reports() {
  const { reportId } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const reports = useQuery({ queryKey: ["reports"], queryFn: api.reports });
  const report = useQuery({ queryKey: ["report", reportId], queryFn: () => api.report(reportId!), enabled: !!reportId });
  const del = useMutation({
    mutationFn: api.deleteReport,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["reports"] });
      navigate("/reports");
    },
  });

  return (
    <div className="mx-auto max-w-7xl px-6 py-8">
      <PageHeader title="Reports" subtitle="Structured evidence reports generated from verified answers — exportable to PDF" />
      <div className="grid gap-6 lg:grid-cols-4">
        <Card className="h-fit">
          <CardHeader title="Generated reports" icon={<FileText className="h-4 w-4" />} />
          {reports.isLoading && <Spinner className="mx-auto my-4" />}
          <ul className="divide-y divide-slate-100">
            {(reports.data ?? []).map((r) => (
              <li key={r.id}>
                <Link to={`/reports/${r.id}`} className={clsx("block px-4 py-3 hover:bg-slate-50", r.id === reportId && "bg-brand-50")}>
                  <p className="line-clamp-2 text-xs font-medium text-slate-700">{r.title}</p>
                  <p className="text-[10px] text-slate-400">{formatDate(r.created_at)}</p>
                </Link>
              </li>
            ))}
          </ul>
          {reports.data?.length === 0 && (
            <EmptyState icon={<FileText className="h-5 w-5" />} title="No reports yet" text="In the assistant, click “Generate report” under an answer." />
          )}
        </Card>

        <div className="lg:col-span-3">
          <ErrorBox error={report.error || del.error} />
          {!reportId ? (
            <Card>
              <EmptyState icon={<FileText className="h-5 w-5" />} title="Select a report" text="Reports contain the question, summary, evidence table, findings, comparisons, limitations and references." />
            </Card>
          ) : report.isLoading ? (
            <Spinner className="mx-auto h-6 w-6" />
          ) : report.data ? (
            <Card>
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-6 py-4">
                <p className="text-sm font-semibold text-slate-800">{report.data.title}</p>
                <div className="flex gap-2">
                  {report.data.conversation_id && (
                    <Link to={`/assistant/${report.data.conversation_id}`}>
                      <Button variant="secondary"><MessageSquareText className="h-4 w-4" /> Conversation</Button>
                    </Link>
                  )}
                  <a href={api.reportPdfUrl(report.data.id)} download>
                    <Button><Download className="h-4 w-4" /> Export PDF</Button>
                  </a>
                  <Button variant="danger" onClick={() => { if (confirm("Delete this report?")) del.mutate(report.data!.id); }}>
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              </div>
              <article className="prose prose-sm max-w-none px-8 py-6 prose-headings:text-brand-900 prose-h2:border-b prose-h2:border-brand-100 prose-h2:pb-1 prose-table:text-xs prose-th:bg-brand-50 prose-th:px-2 prose-td:px-2">
                <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml>
                  {report.data.markdown}
                </ReactMarkdown>
              </article>
            </Card>
          ) : null}
        </div>
      </div>
    </div>
  );
}
