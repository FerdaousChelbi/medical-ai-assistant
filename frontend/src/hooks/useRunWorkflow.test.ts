import { describe, expect, it } from "vitest";
import type { RunEvent } from "../types";
import { applyEvent, emptyWorkflow } from "./useRunWorkflow";

const fold = (events: RunEvent[]) => events.reduce(applyEvent, emptyWorkflow());

describe("applyEvent (workflow reducer)", () => {
  it("tracks parallel agents, durations and the final status", () => {
    const view = fold([
      { type: "run_started" },
      { type: "node_started", node: "analysis" },
      { type: "node_completed", node: "analysis", duration_ms: 100 },
      { type: "decision", decision: "route", reason: "retrieve", plan: ["rag_agent", "research_agent"] },
      { type: "node_started", node: "rag_agent" },
      { type: "node_started", node: "research_agent" },
      { type: "node_completed", node: "research_agent", duration_ms: 30 },
      { type: "node_completed", node: "rag_agent", duration_ms: 50 },
      { type: "run_completed", duration_ms: 500, message_id: "m1" },
    ] as RunEvent[]);
    expect(view.runStatus).toBe("completed");
    expect(view.agents.analysis).toMatchObject({ status: "completed", duration_ms: 100 });
    expect(view.agents.rag.status).toBe("completed");
    expect(view.agents.research.status).toBe("completed");
    expect(view.agents.synthesis.status).toBe("skipped");
    expect(view.decisions[0].plan).toEqual(["rag_agent", "research_agent"]);
    expect(view.messageId).toBe("m1");
    expect(view.steps.every((s) => s.status !== "running")).toBe(true);
  });

  it("marks a failed agent and agents still running when the run fails", () => {
    const view = fold([
      { type: "node_started", node: "research_agent" },
      { type: "node_failed", node: "research_agent", error: "timeout" },
      { type: "node_started", node: "synthesis" },
      { type: "run_failed" },
    ] as RunEvent[]);
    expect(view.agents.research.status).toBe("failed");
    expect(view.agents.research.steps[0].error).toBe("timeout");
    expect(view.agents.synthesis.status).toBe("failed");
    expect(view.runStatus).toBe("failed");
  });

  it("accumulates repeated passes of the same agent (refinement loop)", () => {
    const view = fold([
      { type: "node_started", node: "rag_agent" },
      { type: "node_completed", node: "rag_agent", duration_ms: 10 },
      { type: "node_started", node: "rag_agent" },
      { type: "node_completed", node: "rag_agent", duration_ms: 15 },
    ] as RunEvent[]);
    expect(view.agents.rag.duration_ms).toBe(25);
    expect(view.agents.rag.steps).toHaveLength(2);
    expect(view.steps.filter((s) => s.node === "rag_agent")).toHaveLength(2);
  });

  it("ignores unknown nodes", () => {
    const view = fold([{ type: "node_started", node: "something_else" }] as RunEvent[]);
    expect(view.steps).toHaveLength(0);
  });
});
