import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import {
  BookOpenText,
  FileText,
  FlaskConical,
  History,
  LayoutDashboard,
  Menu,
  MessageSquareText,
  Settings,
  ShieldCheck,
  X,
} from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { api } from "../services/api";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/assistant", label: "Medical AI Assistant", icon: MessageSquareText },
  { to: "/knowledge-base", label: "Knowledge Base", icon: BookOpenText },
  { to: "/research", label: "Scientific Research", icon: FlaskConical },
  { to: "/reports", label: "Reports", icon: FileText },
  { to: "/history", label: "History", icon: History },
  { to: "/settings", label: "Settings", icon: Settings },
];

function ServiceDot({ ok, label }: { ok: boolean | undefined; label: string }) {
  return (
    <div className="flex items-center justify-between text-xs">
      <span className="text-slate-500">{label}</span>
      <span className={clsx("h-2 w-2 rounded-full", ok === undefined ? "bg-slate-300" : ok ? "bg-emerald-500" : "bg-rose-500")} />
    </div>
  );
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 30000 });
  const h = health.data;
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-3 px-5 py-5">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-teal-500 text-white shadow-md shadow-brand-200">
          <ShieldCheck className="h-5 w-5" />
        </div>
        <div>
          <p className="text-sm font-semibold text-slate-900">MedEvidence AI</p>
          <p className="text-[11px] text-slate-500">Multi-agent research assistant</p>
        </div>
      </div>
      <nav className="flex-1 space-y-1 px-3">
        {NAV.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={onNavigate}
            className={({ isActive }) =>
              clsx(
                "flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition",
                isActive ? "bg-brand-50 text-brand-700 ring-1 ring-brand-100" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
              )
            }
          >
            <Icon className="h-4.5 w-4.5" />
            {label}
          </NavLink>
        ))}
      </nav>
      <div className="m-3 space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-3">
        <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">System status</p>
        <ServiceDot label="PostgreSQL" ok={h?.database.reachable} />
        <ServiceDot label="Qdrant" ok={h?.qdrant.reachable} />
        <ServiceDot label={`Ollama · ${h?.ollama.model ?? ""}`} ok={h ? h.ollama.reachable && h.ollama.model_available : undefined} />
        <ServiceDot label="External LLM" ok={h ? h.external_llm.configured : undefined} />
      </div>
      <p className="px-5 pb-4 text-[10px] leading-relaxed text-slate-400">
        Research support only. Not for diagnosis or treatment decisions.
      </p>
    </div>
  );
}

export default function AppLayout() {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex h-full">
      <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white lg:block">
        <Sidebar />
      </aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/30" onClick={() => setOpen(false)} />
          <aside className="absolute left-0 top-0 h-full w-64 bg-white shadow-xl">
            <button className="absolute right-3 top-5 text-slate-500" onClick={() => setOpen(false)} aria-label="Close menu">
              <X className="h-5 w-5" />
            </button>
            <Sidebar onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-slate-200 bg-white px-4 py-3 lg:hidden">
          <button onClick={() => setOpen(true)} aria-label="Open menu">
            <Menu className="h-5 w-5 text-slate-600" />
          </button>
          <span className="text-sm font-semibold">MedEvidence AI</span>
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto scroll-thin">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
