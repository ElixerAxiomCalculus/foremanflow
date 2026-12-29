import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ask, Fault } from "@/api/client";
import type { ReportBlock } from "@/api/events";
import type { Gate, GateNote } from "../chats";

export interface Code {
  system: string;
  code: string;
  description: string;
  score: number;
}
export interface Scope {
  gate: "C1";
  scope: { product: string; process: string | null; market: string | null; decision: string; codes: Code[] } | null;
  variables: {
    inputs: string[];
    outputs: string[];
    dropped: Record<string, string>;
    availability: Record<string, number>;
    vif: Record<string, number>;
    warnings: string[];
  } | null;
  thresholds_calibrated: boolean;
  codes_reviewed: boolean;
  code_note?: string | null;
  technology_covered?: boolean;
}
export interface Peer {
  firm_id: string;
  name: string;
  role: string;
  decision: "include" | "exclude" | "review";
  reason: string;
  found_by: string[];
  evidence: { record_id: string; quote: string | null; source_ref: string | null }[];
  size?: "large" | "medium" | "small" | null;
  sales?: number | null;
  sales_year?: string | null;
}
export interface Peers {
  gate: "C2";
  group?: { id: string; name: string } | null;
  sales_unit?: string;
  peers: Peer[];
  without_evidence: string[];
  thresholds_calibrated: boolean;
}
export interface Final {
  gate: "C3";
  blocks: ReportBlock[];
  claims: number;
  flagged: { claim_key: string; checker: string; decision: string; reason: string }[];
}
export type Pending = Scope | Peers | Final;

export const GATES: Record<Gate, { title: string; ask: string; done: string }> = {
  C1: { title: "Scope and variables", ask: "Is this the right product, and are these the right inputs and outputs?", done: "Scope and variables" },
  C2: { title: "Peers", ask: "Are these the firms to compare with?", done: "Peers" },
  C3: { title: "Final report", ask: "Read the draft below. May the report be released?", done: "Final report" },
};

const NONE = { inputs: [], outputs: [] };
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export interface ScopeDraft {
  product: string;
  codes: Code[];
  inputs: string[];
  outputs: string[];
}
export const scopeDraft = ({ scope, variables }: Scope): ScopeDraft => ({
  product: scope?.product ?? "",
  codes: scope?.codes.map(({ system, code, description, score }) => ({ system, code, description, score })) ?? [],
  inputs: (variables ?? NONE).inputs,
  outputs: (variables ?? NONE).outputs,
});

/** Only what the user changed is sent. */
export function scopeEdits(pending: Scope, draft: ScopeDraft): Partial<ScopeDraft> {
  const old = scopeDraft(pending);
  return Object.fromEntries(Object.entries(draft).filter(([key, value]) => !same(value, old[key as keyof ScopeDraft])));
}

export type Choices = Record<string, "include" | "exclude">;
export const undecided = ({ peers }: Peers, choices: Choices) => peers.filter((p) => p.decision === "review" && !choices[p.firm_id]);

export function peerEdits({ peers }: Peers, choices: Choices): { include?: string[]; exclude?: string[] } {
  const changed = (to: "include" | "exclude") => peers.filter((p) => choices[p.firm_id] === to && p.decision !== to).map((p) => p.firm_id);
  const include = changed("include");
  const exclude = changed("exclude");
  return { ...(include.length ? { include } : {}), ...(exclude.length ? { exclude } : {}) };
}

export interface Order {
  by: "name" | "size" | "sales" | "year";
  down: boolean;
}
const SIZES = ["small", "medium", "large"];

/** The firms that fit the search, sorted; an unknown value always comes last. */
export function sortPeers(peers: Peer[], { by, down }: Order, search: string): Peer[] {
  const value = (p: Peer) => (by === "name" ? p.name : by === "size" ? (p.size ? SIZES.indexOf(p.size) : null) : by === "sales" ? p.sales : p.sales_year) ?? null;
  const words = search.trim().toLowerCase();
  return peers
    .filter((p) => p.name.toLowerCase().includes(words))
    .sort((a, b) => {
      const [x, y] = [value(a), value(b)];
      if (x === null || y === null) return Number(x === null) - Number(y === null);
      const step = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), "en", { numeric: true });
      return (down ? -step : step) || a.name.localeCompare(b.name, "en", { numeric: true });
    });
}

/** What was approved: the proposal with the changes of the user. */
export function accepted(seen: { scope?: Scope; peers?: Peers } = {}, edits: Record<string, unknown> = {}, gate: Gate) {
  const { scope, peers } = seen;
  if (gate === "C1" && scope) {
    const { product, codes, inputs, outputs } = { ...scopeDraft(scope), ...(edits as Partial<ScopeDraft>) };
    return { ...seen, scope: { ...scope, scope: scope.scope && { ...scope.scope, product, codes }, variables: scope.variables && { ...scope.variables, inputs, outputs } } };
  }
  if (gate === "C2" && peers) {
    const { include = [], exclude = [] } = edits as { include?: string[]; exclude?: string[] };
    const decide = (p: Peer): Peer => ({ ...p, decision: include.includes(p.firm_id) ? "include" : exclude.includes(p.firm_id) ? "exclude" : p.decision });
    return { ...seen, peers: { ...peers, peers: peers.peers.map(decide) } };
  }
  return seen;
}

export interface Decision {
  decision: "approve" | "reject";
  edits?: Record<string, unknown>;
  note: string;
}

/** Sends the one final decision of a gate. */
export function useDecision(runId: string, gate: Gate, onDone: (note: GateNote) => void) {
  const store = useQueryClient();
  return useMutation({
    mutationFn: async ({ decision, edits, note }: Decision) => {
      const changed = !!edits && Object.keys(edits).length > 0;
      const kind: GateNote["decision"] = decision === "approve" && changed ? "edit" : decision;
      await ask(
        api.POST("/runs/{run_id}/approvals/{gate}", {
          params: { path: { run_id: runId, gate } },
          body: { decision: kind, ...(kind === "edit" ? { edits } : {}), actor: "user", note },
        }),
      );
      return { gate, decision: kind, note, at: new Date().toISOString(), ...(kind === "edit" ? { edits } : {}) } satisfies GateNote;
    },
    onSuccess: (note) => {
      onDone(note);
      void store.invalidateQueries({ queryKey: ["run", runId] });
    },
    onError: (error) => {
      if (error instanceof Fault && error.code === "out_of_order") void store.invalidateQueries({ queryKey: ["run", runId] });
    },
  });
}
