import type { GateNote } from "../chats";
import { GateFrame, Hint } from "./GateFrame";
import type { Final } from "./gates";

const WHAT: Record<string, string> = { drop: "Dropped", rewrite: "Rewritten" };

/** The question of the last approval; the whole draft stands below it. */
export function FinalGate({ runId, pending, onDone }: { runId: string; pending: Final; onDone: (note: GateNote) => void }) {
  return (
    <GateFrame runId={runId} gate="C3" yes="Release the report" onDone={onDone}>
      <p className="figures">
        The report rests on {pending.claims} claims. {pending.flagged.length === 50 ? "At least 50" : pending.flagged.length || "No"} {pending.flagged.length === 1 ? "statement was" : "statements were"} rewritten or dropped by the checkers.
      </p>
      {pending.flagged.length > 0 && (
        <details>
          <summary className="min-h-10 cursor-pointer content-center underline underline-offset-4">What was rewritten or dropped</summary>
          <ul className="mt-2">
            {pending.flagged.map((f, i) => (
              <li key={i} className="border-t py-2.5">
                {WHAT[f.decision] ?? f.decision}, claim {f.claim_key}
                <span className="block text-muted">{f.reason}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <Hint>Export and questions open when you release the report. The text cannot be edited here. If something is wrong, reject it and start a new run with better data.</Hint>
    </GateFrame>
  );
}
