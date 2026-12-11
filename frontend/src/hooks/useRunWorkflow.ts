import { useEffect, useRef, useState } from "react";
import { api, subscribeRunEvents } from "../services/api";
import type { RunEvent } from "../types";

export type AgentKey = "supervisor" | "analysis" | "rag" | "research" | "verification" | "synthesis";
export type AgentStatus = "idle" | "running" | "completed" | "failed" | "skipped";

export const NODE_TO_AGENT: Record<string, AgentKey> = {
  analysis: "analysis",
  clarification: "analysis",
  supervisor: "supervisor",
  merge_evidence: "supervisor",
  query_refinement: "supervisor",
  safety_response: "supervisor",
  rag_agent: "rag",
  research_agent: "research",
  evidence_assessment: "verification",
  claim_verification: "verification",
  synthesis: "synthesis",
  finalize: "synthesis",
};

export const NODE_LABELS: Record<string, string> = {
  analysis: "Question analysis",
  clarification: "Clarification request",
  supervisor: "Routing decision",
  merge_evidence: "Evidence merge & rerank",
  query_refinement: "Query refinement",
  safety_response: "Safety response",
  rag_agent: "Knowledge base search",
  research_agent: "PubMed / Europe PMC search",
  evidence_assessment: "Evidence assessment",
  claim_verification: "Claim verification",
  synthesis: "Answer synthesis",
  finalize: "Final answer & references",
};

export interface StepView {
  key: string;
  node: string;
  status: "running" | "completed" | "failed";
  duration_ms?: number;
  summary?: Record<string, unknown>;
  error?: string | null;
}

export interface AgentView {
  status: AgentStatus;
  duration_ms: number;
  steps: StepView[];
}

export interface WorkflowView {
  agents: Record<AgentKey, AgentView>;
  steps: StepView[];
  decisions: { decision: string; reason: string; plan?: string[] }[];
  current: AgentKey | null;
  runStatus: "idle" | "queued" | "running" | "completed" | "failed";
  totalMs: number | null;
  messageId: string | null;
}

const emptyAgents = (): Record<AgentKey, AgentView> => ({
  supervisor: { status: "idle", duration_ms: 0, steps: [] },
  analysis: { status: "idle", duration_ms: 0, steps: [] },
  rag: { status: "idle", duration_ms: 0, steps: [] },
  research: { status: "idle", duration_ms: 0, steps: [] },
  verification: { status: "idle", duration_ms: 0, steps: [] },
  synthesis: { status: "idle", duration_ms: 0, steps: [] },
});

export const emptyWorkflow = (): WorkflowView => ({
  agents: emptyAgents(),
  steps: [],
  decisions: [],
  current: null,
  runStatus: "idle",
  totalMs: null,
  messageId: null,
});

/** Pure reducer: folds one run event into the workflow view (exported for tests). */
export function applyEvent(state: WorkflowView, event: RunEvent): WorkflowView {
  const next: WorkflowView = { ...state, agents: { ...state.agents }, steps: [...state.steps], decisions: [...state.decisions] };
  const node = event.node ?? "";
  const agentKey = NODE_TO_AGENT[node];
  switch (event.type) {
    case "run_queued":
      next.runStatus = "queued";
      break;
    case "run_started":
      next.runStatus = "running";
      break;
    case "node_started":
      if (!agentKey) break;
      next.runStatus = next.runStatus === "idle" || next.runStatus === "queued" ? "running" : next.runStatus;
      next.steps.push({ key: `${node}-${next.steps.length}`, node, status: "running" });
      next.agents[agentKey] = { ...next.agents[agentKey], status: "running" };
      next.current = agentKey;
      break;
    case "node_completed":
    case "node_failed": {
      if (!agentKey) break;
      const status = event.type === "node_completed" ? "completed" : "failed";
      const idx = [...next.steps].reverse().findIndex((s) => s.node === node && s.status === "running");
      const step: StepView = {
        key: `${node}-${next.steps.length}`,
        node,
        status,
        duration_ms: event.duration_ms,
        summary: event.summary,
        error: event.error,
      };
      if (idx >= 0) {
        const real = next.steps.length - 1 - idx;
        next.steps[real] = { ...step, key: next.steps[real].key };
      } else {
        next.steps.push(step);
      }
      const agent = next.agents[agentKey];
      const stillRunning = next.steps.some((s) => NODE_TO_AGENT[s.node] === agentKey && s.status === "running");
      next.agents[agentKey] = {
        status: stillRunning ? "running" : status === "failed" && agent.status !== "completed" ? "failed" : status === "failed" ? "failed" : "completed",
        duration_ms: agent.duration_ms + (event.duration_ms ?? 0),
        steps: [...agent.steps, step],
      };
      if (next.current === agentKey && !stillRunning) next.current = null;
      break;
    }
    case "decision":
      next.decisions.push({ decision: event.decision ?? "", reason: event.reason ?? "", plan: event.plan });
      break;
    case "run_completed":
    case "run_failed":
      next.runStatus = event.type === "run_completed" ? "completed" : "failed";
      next.current = null;
      next.totalMs = event.duration_ms ?? next.totalMs;
      next.messageId = event.message_id ?? null;
      (Object.keys(next.agents) as AgentKey[]).forEach((k) => {
        if (next.agents[k].status === "idle") next.agents[k] = { ...next.agents[k], status: "skipped" };
        if (next.agents[k].status === "running") next.agents[k] = { ...next.agents[k], status: "failed" };
      });
      break;
  }
  return next;
}

/** Live (SSE) or replayed workflow state for a run id. */
export function useRunWorkflow(runId: string | null, onFinished?: (messageId: string | null) => void): WorkflowView {
  const [view, setView] = useState<WorkflowView>(emptyWorkflow);
  // Always call the latest callback (it closes over state that changes during a run).
  const onFinishedRef = useRef(onFinished);
  onFinishedRef.current = onFinished;

  useEffect(() => {
    setView(emptyWorkflow());
    if (!runId) return;
    let cancelled = false;
    let latest = emptyWorkflow();
    const unsubscribe = subscribeRunEvents(
      runId,
      (event) => {
        if (cancelled) return;
        latest = applyEvent(latest, event);
        setView(latest);
      },
      async () => {
        if (cancelled) return;
        // Use persisted run data for final durations (also covers replayed runs).
        try {
          const run = await api.run(runId);
          if (cancelled) return;
          if (latest.runStatus !== "completed" && latest.runStatus !== "failed") {
            latest = applyEvent(latest, { type: run.status === "completed" ? "run_completed" : "run_failed" });
          }
          latest = { ...latest, totalMs: run.duration_ms };
          setView(latest);
        } catch {
          /* keep event-derived view */
        }
        onFinishedRef.current?.(latest.messageId);
      },
    );
    return () => {
      cancelled = true;
      unsubscribe();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId]);

  return view;
}
