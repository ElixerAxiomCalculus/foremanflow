import type { AgentStatus, RunEvent } from "@/api/events";
import { STEPS } from "@/content/steps";
import { isOver } from "./words";

export interface StepState {
  step: number;
  name: string;
  state: "idle" | "active" | "waiting" | "done" | "stopped";
  passes: number;
  agents: { id: string; status: AgentStatus }[];
  last: string | null;
}
export interface Progress {
  steps: StepState[];
  status: string;
  gate: "C1" | "C2" | "C3" | null;
  begun: string | null;
  latest: string | null;
}

export const emptyProgress: Progress = {
  steps: Object.entries(STEPS).map(([step, name]) => ({
    step: Number(step),
    name,
    state: "idle",
    passes: 0,
    agents: [],
    last: null,
  })),
  status: "queued",
  gate: null,
  begun: null,
  latest: null,
};

/** The tree after one more event; only events change it. */
export function advance(progress: Progress, event: RunEvent): Progress {
  if (event.kind === "end") {
    const last = event.status === "finished" ? "done" : "stopped";
    const steps = progress.steps.map((s) => (s.state === "active" || s.state === "waiting" ? { ...s, state: last } : s) as StepState);
    return { ...progress, status: event.status, gate: null, steps };
  }
  // Answers to later questions also report agents; they are not part of the run.
  if (isOver(progress.status)) return progress;
  const next = { ...progress, begun: progress.begun ?? event.created_at, latest: event.created_at };
  const change = (edit: (step: StepState) => StepState) =>
    progress.steps.map((s) => (s.step === event.step ? edit(s) : s));

  switch (event.kind) {
    case "step":
      if (event.status === "started")
        return {
          ...next,
          status: "running",
          gate: null,
          steps: change((s) => ({ ...s, name: event.name ?? s.name, state: "active", passes: s.passes + 1 })).map((s) =>
            s.state === "waiting" && s.step !== event.step ? { ...s, state: "done" } : s,
          ),
        };
      return { ...next, steps: change((s) => ({ ...s, state: "done" })) };
    case "agent":
      return {
        ...next,
        // The gatekeeper reports as soon as a gate is answered.
        status: "running",
        gate: null,
        steps: change((s) => ({
          ...s,
          state: s.state === "waiting" ? "done" : s.state,
          last: event.agent_id,
          agents: [...s.agents.filter((a) => a.id !== event.agent_id), { id: event.agent_id!, status: event.status }],
        })),
      };
    case "run": {
      const waiting = event.status === "waiting";
      return {
        ...next,
        status: event.status,
        gate: event.gate,
        // A rejection comes after the gatekeeper has closed the step.
        steps: change((s) => (waiting ? { ...s, state: "waiting" } : event.status === "finished" ? s : { ...s, state: "stopped" })),
      };
    }
    default:
      return next;
  }
}

const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** Real counts of a finished step. */
export function summary(step: StepState): string {
  const total = step.agents.length;
  const by = (status: AgentStatus) => step.agents.filter((a) => a.status === status).length;
  const parts = [count(total, "agent finished", "agents finished")];
  if (by("partial")) parts.push(`${by("partial")} with partial data`);
  if (by("failed")) parts.push(`${by("failed")} failed`);
  return parts.join(", ");
}

const PASS = ["", "", "second pass", "third pass", "fourth pass"];
export const passName = (passes: number) => PASS[passes] ?? (passes > 1 ? `pass ${passes}` : "");
