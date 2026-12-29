import { ArrowDown, ArrowUp, CircleAlert } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Choice, Field, Input } from "@/components/ui/Field";
import type { GateNote } from "../chats";
import { GateFrame, Hint } from "./GateFrame";
import { type Choices, type Order, peerEdits, type Peers, sortPeers, undecided } from "./gates";
import { useSource } from "./SourceSheet";

const sales = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const OPTIONS = [
  { value: "include" as const, label: "Include" },
  { value: "exclude" as const, label: "Leave out" },
];

/** The reason that most firms share is said once, above the table. */
function common(peers: Peers["peers"]): string | null {
  const count = new Map<string, number>();
  for (const p of peers) count.set(p.reason, (count.get(p.reason) ?? 0) + 1);
  const [first] = [...count].sort((a, b) => b[1] - a[1]);
  return first && first[1] > 1 ? first[0] : null;
}

export function PeersGate({ runId, pending, onDone }: { runId: string; pending: Peers; onDone: (note: GateNote) => void }) {
  const [choices, setChoices] = useState<Choices>({});
  const [search, setSearch] = useState("");
  const [order, setOrder] = useState<Order>({ by: "sales", down: true });
  const source = useSource();
  const open = undecided(pending, choices);
  const now = (id: string, first: string): string => choices[id] ?? first;
  const inside = pending.peers.filter((p) => now(p.firm_id, p.decision) === "include").length;
  const stop = open.length ? `${open.length} ${open.length === 1 ? "firm needs" : "firms need"} your decision.` : !inside ? "At least one firm is needed." : undefined;
  const usual = common(pending.peers);
  const shown = sortPeers(pending.peers, order, search);
  const heads: { by: Order["by"]; text: string; right?: boolean }[] = [
    { by: "name", text: "Firm" },
    { by: "size", text: "Size" },
    { by: "sales", text: `Sales${pending.sales_unit ? `, ${pending.sales_unit}` : ""}`, right: true },
    { by: "year", text: "Year" },
  ];
  return (
    <GateFrame runId={runId} gate="C2" edits={peerEdits(pending, choices)} stop={stop} yes="Approve these peers" onDone={onDone}>
      <div>
        {pending.group && (
          <p>
            Peer group: <strong className="font-medium">{pending.group.name}</strong>
          </p>
        )}
        <p className="figures text-muted" role="status">
          {inside} of {pending.peers.length} firms are included.
        </p>
        {usual && (
          <p className="mt-1 text-muted">
            {pending.peers.every((p) => p.reason === usual) ? "All firms" : "Most firms"}: {usual}.
          </p>
        )}
      </div>
      <div className="max-w-sm">
        <Field label="Find a firm">{(p) => <Input {...p} type="search" value={search} onChange={(e) => setSearch(e.target.value)} />}</Field>
      </div>
      <div className="max-h-[560px] overflow-auto" tabIndex={0} role="region" aria-label="Firms to compare with">
        <table className="figures w-full min-w-[760px] text-left">
          <thead className="sticky top-0 z-10 bg-surface text-muted">
            <tr>
              {heads.map(({ by, text, right }) => (
                <th key={by} scope="col" aria-sort={order.by === by ? (order.down ? "descending" : "ascending") : "none"} className={`border-b pr-4 ${right ? "text-right" : ""}`}>
                  <button
                    type="button"
                    className="inline-flex min-h-10 items-center whitespace-nowrap gap-1.5 hover:text-ink"
                    onClick={() => setOrder({ by, down: order.by === by ? !order.down : by === "sales" })}
                  >
                    {text}
                    {order.by === by && (order.down ? <ArrowDown size={15} aria-hidden /> : <ArrowUp size={15} aria-hidden />)}
                  </button>
                </th>
              ))}
              <th scope="col" className="border-b pr-4">
                Source
              </th>
              <th scope="col" className="border-b">
                Decision
              </th>
            </tr>
          </thead>
          <tbody>
            {shown.map((p) => {
              const state = now(p.firm_id, p.decision);
              return (
                <tr key={p.firm_id} className="border-b align-middle last:border-0">
                  <td className="min-w-[190px] py-1 pr-4">
                    <span className={state === "exclude" ? "text-muted line-through" : ""}>{p.name}</span>
                    {state === "review" && (
                      <span className="flex items-center gap-1.5">
                        <CircleAlert size={16} className="shrink-0 text-red" aria-hidden />
                        Decision needed
                      </span>
                    )}
                    {p.reason !== usual && <span className="block max-w-[34ch] text-sm text-muted">{p.reason}</span>}
                  </td>
                  <td className="pr-4">{p.size ?? "unknown"}</td>
                  <td className="pr-4 text-right">{p.sales == null ? "unknown" : sales.format(p.sales)}</td>
                  <td className="pr-4">{p.sales_year ?? "unknown"}</td>
                  <td className="max-w-[220px] pr-4">
                    {pending.without_evidence.includes(p.firm_id)
                      ? "Please check: nothing is stored that shows what this firm makes."
                      : p.evidence.map((e) => (
                          <Button key={e.record_id} look="plain" fit="tight" className="-ml-2.5" title={e.source_ref ?? undefined} aria-label={e.source_ref ? `Source: ${e.source_ref}` : undefined} onClick={() => source.record(e.record_id)}>
                            <span className="underline underline-offset-4">Source</span>
                          </Button>
                        ))}
                  </td>
                  <td className="py-1">
                    <Choice label={`Decision for ${p.name}`} value={state as "include"} options={OPTIONS} onChange={(v) => setChoices({ ...choices, [p.firm_id]: v })} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {!shown.length && <p className="py-4 text-muted">No firm has this name.</p>}
      </div>
      <div className="grid gap-2">
        <Hint>Large, medium and small describe the sales within this group. They say nothing about efficiency.</Hint>
        <Hint>To add a firm, send a peer list or a panel for this group under Files and start a new run.</Hint>
        {!pending.thresholds_calibrated && <Hint>The limits for a good peer are starting values that nobody has set for your industry yet.</Hint>}
      </div>
    </GateFrame>
  );
}
