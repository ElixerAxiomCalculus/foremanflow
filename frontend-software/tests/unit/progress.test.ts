import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { parseEvent, type RunEvent, splitEvents } from "@/api/events";
import { advance, emptyProgress, passName, summary } from "@/console/progress";
import { ACTIVITY, STEPS } from "@/content/steps";

const read = (name: string) => readFileSync(new URL(`../fixtures/${name}`, import.meta.url), "utf8");
const events = splitEvents(read("events.txt")).events.map(parseEvent);
const step = (n: number, status: "started" | "finished"): RunEvent => ({
  kind: "step", step: n, status, agent_id: null, created_at: "2026-01-01T00:00:00Z",
});
const agent = (n: number, id: string, status: "ok" | "partial" | "failed"): RunEvent => ({
  kind: "agent", step: n, status, agent_id: id, created_at: "2026-01-01T00:00:00Z",
});

describe("progress tree", () => {
  it("ends with thirteen finished steps", () => {
    const end = events.reduce(advance, emptyProgress);
    expect(end.steps.map((s) => s.state)).toEqual(Array(13).fill("done"));
    expect(end.status).toBe("finished");
    const seen = new Set(events.flatMap((e) => (e.kind === "agent" ? [`${e.step} ${e.agent_id}`] : [])));
    expect(end.steps.reduce((n, s) => n + s.agents.length, 0)).toBe(seen.size);
  });

  it("has at most one active or waiting step, and stops at three gates", () => {
    let now = emptyProgress;
    const gates: string[] = [];
    for (const event of events) {
      now = advance(now, event);
      expect(now.steps.filter((s) => s.state === "active" || s.state === "waiting").length).toBeLessThan(2);
      if (now.gate) gates.push(now.gate);
    }
    expect(gates).toEqual(["C1", "C2", "C3"]);
  });

  it("shows a repeated step once, as a second pass", () => {
    const all = [step(4, "started"), agent(4, "M07.1", "failed"), step(4, "finished"), step(4, "started")];
    const four = (list: RunEvent[]) => list.reduce(advance, emptyProgress).steps[3];
    expect(passName(four(all).passes)).toBe("second pass");
    expect(four(all).state).toBe("active");
    const done = four([...all, agent(4, "M07.1", "partial"), agent(4, "M07.2", "ok"), step(4, "finished")]);
    expect(summary(done)).toBe("2 agents finished, 1 with partial data");
  });

  it("knows the names of all steps and modules", () => {
    for (const e of events) if (e.kind === "step" && e.name) expect(STEPS[e.step]).toBe(e.name);
    const agents: { module: string }[] = JSON.parse(read("run.json")).agents.agents;
    expect(new Set(agents.map((a) => a.module))).toEqual(new Set(Object.keys(ACTIVITY)));
  });
});

it.each(["rejected", "cancelled", "failed"])("the step where a run was %s is marked", (status) => {
  const base = { step: 2, agent_id: null, created_at: "2026-12-28T11:40:54Z" };
  const events: RunEvent[] = [
    { ...base, kind: "step", status: "started", name: "Scope and variables" },
    { ...base, kind: "step", status: "finished" },
    { ...base, kind: "run", status: "waiting", gate: "C1" },
    { ...base, kind: "agent", agent_id: "M01.4", status: "ok" },
    { ...base, kind: "run", status, gate: null },
    { kind: "end", status },
  ];
  expect(events.reduce(advance, emptyProgress).steps[1].state).toBe("stopped");
});

it("agents that answer a question later do not change a finished run", () => {
  const base = { step: 13, agent_id: null };
  const events: RunEvent[] = [
    { ...base, kind: "step", status: "started", created_at: "2026-12-28T11:40:00Z", name: "Deliver and learn" },
    { ...base, kind: "step", status: "finished", created_at: "2026-12-28T11:41:00Z" },
    { ...base, kind: "run", status: "finished", gate: null, created_at: "2026-12-28T11:41:01Z" },
  ];
  const over = events.reduce(advance, emptyProgress);
  expect(advance(over, { ...base, kind: "agent", agent_id: "M24.5", status: "ok", created_at: "2026-12-28T12:30:00Z" })).toBe(over);
  expect(over.latest).toBe("2026-12-28T11:41:01Z");
});
