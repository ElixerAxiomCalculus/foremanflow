import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, PanelRightClose, PanelRightOpen, Square } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { api, ask } from "@/api/client";
import { useNames } from "@/api/queries";
import { transport } from "@/api/transport";
import { Bearing } from "@/components/bearing/Bearing";
import { Button } from "@/components/ui/Button";
import { Toggle } from "@/components/ui/Field";
import { Ask } from "@/components/ui/Layer";
import { Trouble } from "@/components/ui/States";
import { Card, FileNote, You } from "../Bubble";
import { type GateNote, type RunChat, useDraft } from "../chats";
import { ProgressTree } from "../ProgressTree";
import { GATES } from "./gates";
import { useNotice } from "./useNotice";
import type { Run } from "./useRun";

const DONE = { approve: "Approved", edit: "Changed and approved", reject: "Rejected" };
const Decided = ({ note }: { note: GateNote }) => (
  <You>
    {DONE[note.decision]}: {GATES[note.gate].done.toLowerCase()}
    {note.note && `. ${note.note}`}
  </You>
);

const ENDS: Record<string, { title: string; text: string }> = {
  failed: { title: "The run failed", text: "No report was made. What you entered and the files are still saved." },
  cancelled: { title: "The run was stopped", text: "No report was made. What you entered and the files are still saved." },
  rejected: { title: "The run ended with your rejection", text: "No report was made. Change the figures or files and start a new one." },
};

function Ended({ status, message, companyId }: { status: string; message: string; companyId: string }) {
  const go = useNavigate();
  const { reset, patch, say } = useDraft();
  const end = ENDS[status];
  if (!end) return null;
  return (
    <Card>
      <p className="flex items-center gap-2.5 text-xl">
        {status === "failed" && <CircleAlert size={20} className="shrink-0 text-red" aria-hidden />}
        {end.title}
      </p>
      {status === "failed" && message && <p className="mt-1 [overflow-wrap:anywhere]">Error: {message}</p>}
      {status === "cancelled" && message && <p className="mt-1">{message}</p>}
      <p className="mt-1 text-muted">{end.text}</p>
      <Button
        className="mt-4"
        onClick={() => {
          reset();
          patch({ companyId });
          say({ kind: "agent", text: "Check the figures, then start again." });
          void go("/console");
        }}
      >
        Prepare a new run
      </Button>
    </Card>
  );
}

interface Props {
  run: Run;
  runId: string;
  chat: RunChat;
  paper?: { open: boolean; onToggle: () => void };
  onReview: () => void;
  children?: ReactNode;
}

/** Left side: what was said, the progress tree, decisions, and the end. */
export function Chat({ run, runId, chat, paper, onReview, children }: Props) {
  const names = useNames();
  const store = useQueryClient();
  const [asking, setAsking] = useState(false);
  const { progress, pending, over, status, state } = run;
  const notice = useNotice(pending?.gate ?? null);
  const gateCard = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (pending?.gate) gateCard.current?.scrollIntoView({ block: "end" });
  }, [pending?.gate, run.events.length]);
  const cancel = useMutation({
    mutationFn: () => ask(api.POST("/runs/{run_id}/cancel", { params: { path: { run_id: runId } } })),
    onSettled: () => void store.invalidateQueries({ queryKey: ["run", runId] }),
  });
  const speed = pending ? 0 : over ? 0.3 : run.linked ? 1.5 : 0;
  return (
    <div className="mx-auto grid max-w-[560px] gap-5 px-5 py-6 md:px-8">
      <header className="flex items-center gap-4">
        <Bearing className="size-[88px] shrink-0" speed={speed} fps={12} />
        <div className="min-w-0 flex-1">
          <h1 className="text-xl">{over ? "Analysis" : pending ? "Waiting for your decision" : "At work"}</h1>
        </div>
        {paper && (
          <Button look="plain" fit="icon" className="" onClick={paper.onToggle} aria-expanded={paper.open} aria-label={paper.open ? "Close the dashboard" : "Open the dashboard"}>
            {paper.open ? <PanelRightClose size={20} strokeWidth={1.5} aria-hidden /> : <PanelRightOpen size={20} strokeWidth={1.5} aria-hidden />}
          </Button>
        )}
      </header>
      {!over && <p className="-mt-2 text-muted">{transport().mode === "recorded" ? "A recorded run with adjusted speed. A real run takes from two to about twenty minutes." : "This can take from two to about twenty minutes. It goes on when you close the page."}</p>}
      {chat.before.map((m, i) =>
        m.kind === "you" ? <You key={i}>{m.text}</You> : m.kind === "file" ? <FileNote key={i} file={m} /> : m.kind === "agent" ? <p key={i}>{m.text}</p> : null,
      )}
      <Card className="p-5!">
        <ProgressTree progress={over && !progress.begun ? { ...progress, status } : progress} names={names} live={!over && !!progress.begun} fold />
        {!over && (
          <div className="border-t pt-3">
            {notice.possible && transport().mode === "live" && <Toggle label="Tell me when a decision is needed" checked={notice.on} onCheckedChange={(v) => void notice.set(v)} />}
            <Button className="mt-2" onClick={() => setAsking(true)} disabled={cancel.isPending || transport().mode === "recorded"}>
              <Square size={14} strokeWidth={2} aria-hidden />
              {cancel.isPending ? "Stopping" : "Stop the run"}
            </Button>
          </div>
        )}
      </Card>
      {!run.linked && !run.fault && (
        <p role="status" className="flex items-center gap-2.5">
          <CircleAlert size={18} className="shrink-0 text-red" aria-hidden />
          Connection lost. Trying again.
        </p>
      )}
      {(run.fault ?? state.error ?? cancel.error) && <Trouble error={run.fault ?? state.error ?? cancel.error} onRetry={run.retry} />}
      {chat.decided?.map((d) => <Decided key={d.gate} note={d} />)}
      {pending && (
        <div ref={gateCard} role="status" className="scroll-mb-6">
          <Card className="border-muted">
            <p className="text-muted">Your decision, {Number(pending.gate[1])} of 3</p>
            <h2 className="text-xl">{GATES[pending.gate].title}</h2>
            <p>{GATES[pending.gate].ask}</p>
            <Button className="mt-4" onClick={onReview}>
              Look at it
            </Button>
          </Card>
        </div>
      )}
      {over && <Ended status={status} message={state.data?.message ?? ""} companyId={state.data?.company_id ?? ""} />}
      {children}
      <Ask
        open={asking}
        onOpenChange={setAsking}
        title="Stop this run?"
        about="It ends without a report and cannot go on later. What you entered stays saved."
        yes="Stop the run"
        no="Let it go on"
        onYes={() => cancel.mutate()}
      />
    </div>
  );
}
