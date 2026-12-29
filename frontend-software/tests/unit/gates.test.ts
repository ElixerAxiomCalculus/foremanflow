import { expect, test } from "vitest";
import { accepted, type Peers, peerEdits, type Scope, scopeDraft, scopeEdits, sortPeers, undecided } from "@/console/run/gates";
import saved from "../fixtures/run.json";

const C1 = saved.gates.C1 as unknown as Scope;
const C2 = saved.gates.C2 as unknown as Peers;

test("scope: only changed parts are sent", () => {
  const draft = scopeDraft(C1);
  expect(scopeEdits(C1, draft)).toEqual({});
  expect(scopeEdits(C1, { ...draft, product: "roller bearings" })).toEqual({ product: "roller bearings" });
  expect(Object.keys(scopeEdits(C1, { ...draft, codes: draft.codes.slice(1) }))).toEqual(["codes"]);
  expect(Object.keys(draft.codes[0]).sort()).toEqual(["code", "description", "score", "system"]);
});

test("peers: a firm in review needs a decision, and only changes are sent", () => {
  const review = { ...C2, peers: C2.peers.map((p, i) => (i === 0 ? { ...p, decision: "review" as const } : p)) };
  const [first, second, third] = review.peers.map((p) => p.firm_id);
  expect(undecided(review, {}).map((p) => p.firm_id)).toEqual([first]);
  expect(undecided(review, { [first]: "include" })).toEqual([]);
  expect(peerEdits(review, { [first]: "include", [second]: "include", [third]: "exclude" })).toEqual({ include: [first], exclude: [third] });
  expect(peerEdits(review, {})).toEqual({});
});

test("peers are sorted and searched; an unknown value comes last", () => {
  const firm = (name: string, sales: number | null, size: "large" | "medium" | "small" | null) => ({ ...C2.peers[0], firm_id: name, name, sales, size, sales_year: "FY2025" });
  const all = [firm("Firm 10", 5, "medium"), firm("Firm 2", null, null), firm("Firm 1", 9, "large"), firm("Firm 3", 1, "small")];
  const names = (by: "name" | "size" | "sales", down: boolean, text = "") => sortPeers(all, { by, down }, text).map((p) => p.name);
  expect(names("name", false)).toEqual(["Firm 1", "Firm 2", "Firm 3", "Firm 10"]);
  expect(names("sales", true)).toEqual(["Firm 1", "Firm 10", "Firm 3", "Firm 2"]);
  expect(names("size", false)).toEqual(["Firm 3", "Firm 10", "Firm 1", "Firm 2"]);
  expect(names("name", false, "firm 1")).toEqual(["Firm 1", "Firm 10"]);
});

test("the dashboard shows what was approved", () => {
  const firm = C2.peers[0].firm_id;
  expect(accepted({ peers: C2 }, { exclude: [firm] }, "C2").peers?.peers[0].decision).toBe("exclude");
  expect(accepted({ scope: C1 }, { product: "x" }, "C1").scope?.scope?.product).toBe("x");
});
