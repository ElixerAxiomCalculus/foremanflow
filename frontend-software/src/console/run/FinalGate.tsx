import type { GateNote } from "../chats";
import { SECTIONS } from "../words";
import { GateFrame, Hint } from "./GateFrame";
import type { Final } from "./gates";

const WHAT: Record<string, string> = { drop: "Dropped", rewrite: "Rewritten" };

export function FinalGate({ runId, pending, onDone }: { runId: string; pending: Final; onDone: (note: GateNote) => void }) {
  const sections = [...new Set(pending.blocks.map((b) => b.section))];
  return (
    <GateFrame runId={runId} gate="C3" yes="Release the report" onDone={onDone}>
      <p className="figures">
        The report rests on {pending.claims} claims. {pending.flagged.length === 50 ? "At least 50" : pending.flagged.length || "No"} {pending.flagged.length === 1 ? "statement was" : "statements were"} rewritten or dropped by the checkers.
      </p>
      <div>
        <h3 className="text-lg">Outline</h3>
        <ol className="mt-2">
          {sections.map((s) => {
            const titles = [...new Set(pending.blocks.filter((b) => b.section === s).map((b) => b.title))];
            return (
              <li key={s} className="grid gap-x-5 border-t py-2.5 sm:grid-cols-[140px_1fr]">
                <span>{SECTIONS[s] ?? s}</span>
                <span className="text-muted">{titles.join(" · ")}</span>
              </li>
            );
          })}
        </ol>
      </div>
      {pending.flagged.length > 0 && (
        <div>
          <h3 className="text-lg">Rewritten or dropped</h3>
          <ul className="mt-2">
            {pending.flagged.map((f, i) => (
              <li key={i} className="border-t py-2.5">
                {WHAT[f.decision] ?? f.decision}, claim {f.claim_key}
                <span className="block text-muted">{f.reason}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <Hint>The text cannot be edited here. If something is wrong, reject it and start a new run with better data.</Hint>
    </GateFrame>
  );
}
