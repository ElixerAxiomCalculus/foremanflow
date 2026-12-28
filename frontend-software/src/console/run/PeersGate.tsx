import { CircleAlert } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Choice } from "@/components/ui/Field";
import type { GateNote } from "../chats";
import { GateFrame, Hint } from "./GateFrame";
import { type Choices, peerEdits, type Peers, undecided } from "./gates";
import { useSource } from "./SourceSheet";

const OPTIONS = [
  { value: "include" as const, label: "Include" },
  { value: "exclude" as const, label: "Leave out" },
];

export function PeersGate({ runId, pending, onDone }: { runId: string; pending: Peers; onDone: (note: GateNote) => void }) {
  const [choices, setChoices] = useState<Choices>({});
  const source = useSource();
  const open = undecided(pending, choices);
  const now = (id: string, first: string): string => choices[id] ?? first;
  const inside = pending.peers.filter((p) => now(p.firm_id, p.decision) === "include").length;
  const stop = open.length ? `${open.length} ${open.length === 1 ? "firm needs" : "firms need"} your decision.` : !inside ? "At least one firm is needed." : undefined;
  return (
    <GateFrame runId={runId} gate="C2" edits={peerEdits(pending, choices)} stop={stop} yes="Approve these peers" onDone={onDone}>
      <p className="figures text-muted" role="status">
        {inside} of {pending.peers.length} firms are included.
      </p>
      <ul>
        {pending.peers.map((p) => {
          const state = now(p.firm_id, p.decision);
          return (
            <li key={p.firm_id} className="grid gap-x-6 gap-y-2 border-t py-4 lg:grid-cols-[1fr_auto]">
              <div className="min-w-0">
                <p className="flex flex-wrap items-baseline gap-x-3">
                  <span className={state === "exclude" ? "text-muted line-through" : ""}>{p.name}</span>
                  <span className="text-muted">{p.role.replaceAll("_", " ")}</span>
                  {state === "review" && (
                    <span className="inline-flex items-center gap-1.5 self-center">
                      <CircleAlert size={16} className="text-red" aria-hidden />
                      Decision needed
                    </span>
                  )}
                </p>
                <p className="text-muted">{p.reason}</p>
                {pending.without_evidence.includes(p.firm_id) ? (
                  <p>Please check: nothing is stored that shows what this firm makes.</p>
                ) : (
                  p.evidence.map((e) => (
                    <Button key={e.record_id} look="plain" fit="tight" className="figures -ml-2.5 max-w-full text-left whitespace-normal!" onClick={() => source.record(e.record_id)}>
                      <span>
                        {e.quote && `“${e.quote}” `}
                        <span className="underline underline-offset-4">{e.source_ref ?? "source"}</span>
                      </span>
                    </Button>
                  ))
                )}
              </div>
              <div className="self-start">
                <Choice label={`Decision for ${p.name}`} value={state as "include"} options={OPTIONS} onChange={(v) => setChoices({ ...choices, [p.firm_id]: v })} />
              </div>
            </li>
          );
        })}
      </ul>
      <Hint>To add a firm, send a peer list under Files and start a new run.</Hint>
      {!pending.thresholds_calibrated && <Hint>The limits for a good peer are starting values that nobody has set for your industry yet.</Hint>}
    </GateFrame>
  );
}
