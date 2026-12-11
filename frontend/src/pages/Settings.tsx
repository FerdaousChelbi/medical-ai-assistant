import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Cpu, Database, Lock, Server, SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import { Badge, Card, CardHeader, ErrorBox, PageHeader, Spinner } from "../components/ui";
import { api } from "../services/api";
import type { Provider } from "../types";
import { getDefaultProvider } from "./Assistant";

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 py-2 text-sm">
      <span className="text-slate-500">{label}</span>
      <span className="text-right font-medium text-slate-800">{value}</span>
    </div>
  );
}

const Ok = ({ ok, yes = "Online", no = "Offline" }: { ok: boolean; yes?: string; no?: string }) => <Badge tone={ok ? "green" : "red"}>{ok ? yes : no}</Badge>;

export default function Settings() {
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 10000 });
  const [provider, setProvider] = useState<Provider>(getDefaultProvider);
  const s = settings.data;
  const h = health.data;

  const choose = (p: Provider) => {
    setProvider(p);
    try {
      localStorage.setItem("medai.provider", p);
    } catch {
      /* storage unavailable */
    }
  };

  return (
    <div className="mx-auto max-w-5xl px-6 py-8">
      <PageHeader title="Settings" subtitle="Configuration is read from environment variables (.env). Secrets are never displayed." />
      <ErrorBox error={settings.error || health.error} />
      {(!s || !h) && <Spinner className="mx-auto h-6 w-6" />}
      {s && h && (
        <div className="grid gap-6 md:grid-cols-2">
          <Card>
            <CardHeader title="Language model provider" subtitle="Used by the assistant and the comparison tool" icon={<Cpu className="h-4 w-4" />} />
            <div className="space-y-2 p-5">
              {(["ollama", "openai"] as Provider[]).map((p) => {
                const info = s.providers[p];
                const available = p === "ollama" ? h.ollama.reachable && h.ollama.model_available : info.available;
                return (
                  <button key={p} disabled={!available} onClick={() => choose(p)} className={clsx("w-full rounded-xl border p-3 text-left transition disabled:cursor-not-allowed disabled:opacity-50", provider === p ? "border-brand-400 bg-brand-50 ring-2 ring-brand-100" : "border-slate-200 hover:border-brand-200")}>
                    <div className="flex items-center justify-between">
                      <p className="text-sm font-semibold text-slate-800">{p === "ollama" ? "Local (Ollama)" : "External API (OpenAI-compatible)"}</p>
                      <Ok ok={available} yes="Available" no={p === "openai" ? "Not configured" : "Unavailable"} />
                    </div>
                    <p className="mt-0.5 text-xs text-slate-500">{info.model} · {info.base_url}</p>
                    {p === "openai" && <p className="mt-1 text-[11px] text-amber-700">Questions and retrieved evidence are sent to the external provider.</p>}
                  </button>
                );
              })}
              <p className="text-[11px] text-slate-500">Default provider stored in this browser. To configure the external API, set OPENAI_API_KEY, OPENAI_BASE_URL and OPENAI_MODEL in .env and restart the backend.</p>
            </div>
          </Card>

          <Card>
            <CardHeader title="Services" icon={<Server className="h-4 w-4" />} />
            <div className="divide-y divide-slate-100 px-5 py-2">
              <Row label="PostgreSQL" value={<Ok ok={h.database.reachable} />} />
              <Row label="Qdrant" value={<span className="flex items-center gap-2"><span className="text-xs text-slate-500">{h.qdrant.points ?? 0} vectors</span><Ok ok={h.qdrant.reachable} /></span>} />
              <Row label="Ollama server" value={<Ok ok={h.ollama.reachable} />} />
              <Row label={`Model ${h.ollama.model}`} value={<Ok ok={h.ollama.model_available} yes="Pulled" no="Not pulled" />} />
              <Row label="External LLM" value={<Ok ok={h.external_llm.configured} yes="Configured" no="Not configured" />} />
            </div>
          </Card>

          <Card>
            <CardHeader title="Retrieval pipeline" icon={<Database className="h-4 w-4" />} />
            <div className="divide-y divide-slate-100 px-5 py-2">
              <Row label="Dense embeddings" value={s.embedding_model} />
              <Row label="Sparse (keyword)" value={s.sparse_model} />
              <Row label="Reranker" value={s.reranker_model} />
              <Row label="External sources" value={s.external_sources.join(" · ")} />
              <Row label="Uploads" value={`${s.uploads.allowed.join(", ")} · max ${s.uploads.max_upload_mb} MB · OCR ${s.uploads.ocr_enabled ? "on" : "off"}`} />
            </div>
          </Card>

          <Card>
            <CardHeader title="Workflow parameters" icon={<SlidersHorizontal className="h-4 w-4" />} />
            <div className="divide-y divide-slate-100 px-5 py-2">
              {Object.entries(s.workflow).map(([k, v]) => <Row key={k} label={k.replace(/_/g, " ")} value={v} />)}
              <Row label="Prompt version" value={s.prompt_version} />
            </div>
          </Card>

          <Card className="md:col-span-2">
            <CardHeader title="Privacy & safety" icon={<Lock className="h-4 w-4" />} />
            <ul className="list-disc space-y-1 px-10 py-4 text-sm text-slate-600">
              <li>This application is a research and information tool. It does not diagnose, prescribe or replace a healthcare professional.</li>
              <li>Do not upload or type identifiable patient data. No regulatory compliance (GDPR, HIPAA, medical-device) is claimed.</li>
              <li>In local mode all processing stays on this machine; the external provider is opt-in.</li>
              <li>Retrieved document text is treated as untrusted data and isolated from system instructions (prompt-injection mitigation, not a guarantee).</li>
              <li>Authentication is not implemented in this version: deploy only on a trusted local machine or network.</li>
            </ul>
          </Card>
        </div>
      )}
    </div>
  );
}
