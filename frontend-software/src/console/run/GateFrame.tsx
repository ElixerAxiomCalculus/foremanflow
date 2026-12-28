import { Info } from "lucide-react";
import { type ReactNode, useState } from "react";
import { transport } from "@/api/transport";
import { Button } from "@/components/ui/Button";
import { Field, TextArea } from "@/components/ui/Field";
import { Ask } from "@/components/ui/Layer";
import { Trouble } from "@/components/ui/States";
import type { Gate, GateNote } from "../chats";
import { GATES, useDecision } from "./gates";

export const Hint = ({ children }: { children: ReactNode }) => (
  <p className="flex gap-2.5 text-muted">
    <Info size={18} strokeWidth={1.5} className="mt-1 shrink-0" aria-hidden />
    <span>{children}</span>
  </p>
);

interface Props {
  runId: string;
  gate: Gate;
  edits?: Record<string, unknown>;
  stop?: string;
  yes: string;
  onDone: (note: GateNote) => void;
  children: ReactNode;
}

/** Frame of an approval: the content, a note, and the two final answers. */
export function GateFrame({ runId, gate, edits, stop, yes, onDone, children }: Props) {
  const [note, setNote] = useState("");
  const [ask, setAsk] = useState(false);
  const send = useDecision(runId, gate, onDone);
  const fixed = transport().mode === "recorded";
  const changed = !!edits && Object.keys(edits).length > 0;
  return (
    <section aria-label={`Approval: ${GATES[gate].title}`} className="grid gap-6 rounded-card border border-muted bg-surface p-5 md:p-7">
      <header>
        <p className="text-muted">Your decision, {Number(gate[1])} of 3</p>
        <h2 className="text-2xl">{GATES[gate].title}</h2>
        <p className="mt-1">{GATES[gate].ask}</p>
      </header>
      {fixed && <Hint>Changes are switched off here, because the run is already recorded. In the app you can edit all of this.</Hint>}
      <fieldset disabled={fixed} className="contents">
        {children}
      </fieldset>
      <footer className="grid gap-4 border-t pt-5">
        <Field label="Note" hint="Stored with your decision. You can leave it empty.">
          {(p) => <TextArea {...p} rows={2} disabled={fixed} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />}
        </Field>
        {send.error && <Trouble error={send.error} />}
        <div className="flex flex-wrap items-center gap-3">
          <Button look="main" disabled={!!stop || send.isPending} onClick={() => send.mutate({ decision: "approve", edits, note: note.trim() })}>
            {send.isPending ? "Sending" : changed ? "Save changes and go on" : yes}
          </Button>
          <Button disabled={fixed || send.isPending} onClick={() => setAsk(true)}>
            Reject
          </Button>
          <p className="text-muted" role="status">
            {stop ?? "A decision is final."}
          </p>
        </div>
      </footer>
      <Ask
        open={ask}
        onOpenChange={setAsk}
        title="Reject and end this run?"
        about="The run ends without a report and cannot be opened again. You can start a new one."
        yes="Reject the run"
        onYes={() => send.mutate({ decision: "reject", note: note.trim() })}
      />
    </section>
  );
}
