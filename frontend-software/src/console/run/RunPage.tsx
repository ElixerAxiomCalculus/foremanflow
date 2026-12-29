import { motion } from "motion/react";
import { Tabs } from "radix-ui";
import { useEffect, useMemo, useRef, useState } from "react";
import { Group, Panel, Separator } from "react-resizable-panels";
import { Link, useParams } from "react-router";
import { useStill, useWide } from "@/app/hooks";
import { Button } from "@/components/ui/Button";
import { Empty, Loading } from "@/components/ui/States";
import type { GateNote } from "../chats";
import { claimMap } from "../report/model";
import { Composer } from "../Composer";
import { Chat } from "./Chat";
import { Finished, Working } from "./Dashboard";
import { FollowUp } from "./FollowUp";
import { FinalGate } from "./FinalGate";
import { accepted, type Pending } from "./gates";
import { PeersGate } from "./PeersGate";
import { ScopeGate } from "./ScopeGate";
import { SourceSheet } from "./SourceSheet";
import { useChat } from "./useChat";
import { blocksOf, useRun } from "./useRun";

function Gate(props: { runId: string; pending: Pending; onDone: (note: GateNote) => void }) {
  const { pending, ...rest } = props;
  if (pending.gate === "C1") return <ScopeGate {...rest} pending={pending} />;
  if (pending.gate === "C2") return <PeersGate {...rest} pending={pending} />;
  return <FinalGate {...rest} pending={pending} />;
}

export default function RunPage() {
  const { runId = "" } = useParams();
  return <One key={runId} runId={runId} />;
}

function One({ runId }: { runId: string }) {
  const run = useRun(runId);
  const [chat, change] = useChat(runId);
  const [tab, setTab] = useState("chat");
  const still = useStill();
  const wide = useWide("(min-width: 768px)");
  const paper = useRef<HTMLDivElement>(null);
  const { pending } = run;
  const released = useMemo(() => blocksOf(run.events), [run.events]);
  // Before the last approval the same report is shown as a draft.
  const draft = pending?.gate === "C3" ? pending.blocks : undefined;
  const blocks = draft ?? released;
  const claims = useMemo(() => claimMap(blocks), [blocks]);
  const [wanted, setWanted] = useState<{ claim: string; turn: number } | null>(null);
  // A new gate opens the dashboard again after it was closed.
  const moment = pending?.gate ?? "";
  const [closedAt, setClosedAt] = useState<string | null>(null);
  const open = closedAt !== moment;
  const setOpen = (on: boolean) => setClosedAt(on ? null : moment);

  useEffect(() => {
    if (pending?.gate === "C1") change((c) => ({ ...c, seen: { ...c.seen, scope: pending } }));
    if (pending?.gate === "C2") change((c) => ({ ...c, seen: { ...c.seen, peers: pending } }));
    paper.current?.scrollTo({ top: 0 });
    // The content of an open gate does not change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending?.gate]);

  if (run.fault?.code === "not_found" || (!run.state.data && run.state.error && "code" in run.state.error && run.state.error.code === "not_found"))
    return (
      <main className="grid flex-1 content-center px-5">
        <h1 className="sr-only">Run not found</h1>
        <Empty title="This run does not exist">
          <p>The service does not know it. It may belong to another installation.</p>
          <Button asChild>
            <Link to="/console">Start a new analysis</Link>
          </Button>
        </Empty>
      </main>
    );
  if (!chat)
    return (
      <main className="grid flex-1 content-center">
        <Loading>Opening the run</Loading>
      </main>
    );

  const done = (note: GateNote) => {
    change((c) => ({ ...c, seen: accepted(c.seen, note.edits, note.gate), decided: [...(c.decided ?? []).filter((d) => d.gate !== note.gate), note] }));
    setTab("chat");
  };
  const review = () => {
    setOpen(true);
    setTab("dashboard");
    paper.current?.scrollTo({ top: 0, behavior: still ? "auto" : "smooth" });
  };
  const show = (claim: string) => {
    setWanted((w) => ({ claim, turn: (w?.turn ?? 0) + 1 }));
    setOpen(true);
    setTab("dashboard");
  };
  const finished = run.status === "finished";
  const left = (
    <div className="flex h-full flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto">
      <Chat run={run} runId={runId} chat={chat} onReview={review} paper={wide ? { open, onToggle: () => setOpen(!open) } : undefined}>
          <FollowUp runId={runId} chat={chat} change={change} finished={finished} blocks={blocks} onClaim={show} />
        </Chat>
      </div>
      {finished ? (
        <div className="mx-auto w-full max-w-[560px] px-5 pb-5 md:px-8">
          <Composer
            placeholder="Ask about this report"
            max={500}
            least={3}
            note="Answers come only from the checked findings of this report."
            onSend={(question) => change((c) => ({ ...c, asked: [...c.asked, { id: crypto.randomUUID(), question, state: "waiting" }] }))}
          />
        </div>
      ) : (
        !run.over && <p className="mx-auto w-full max-w-[560px] px-5 pb-5 text-muted md:px-8">You can ask questions here when the report is released.</p>
      )}
    </div>
  );
  const right = (
    <motion.div
      ref={paper}
      className="h-full overflow-y-auto md:border-l"
      initial={still ? { opacity: 0 } : { x: "100%" }}
      animate={still ? { opacity: 1 } : { x: 0 }}
      transition={{ duration: still ? 0.15 : 0.6, ease: [0.3, 0, 0.1, 1] }}
    >
      <div className="mx-auto grid max-w-[1040px] gap-5 px-5 py-6 md:px-8">
        {pending && <Gate key={pending.gate} runId={runId} pending={pending} onDone={done} />}
        {blocks.length ? <Finished run={run} runId={runId} chat={chat} blocks={blocks} wanted={wanted} draft={!!draft} /> : <Working run={run} chat={chat} />}
      </div>
    </motion.div>
  );
  if (!wide)
    return (
      <main className="flex min-h-0 flex-1 flex-col">
        <Tabs.Root
          value={tab}
          onValueChange={(t) => {
            setTab(t);
            setWanted(null);
          }}
          className="flex min-h-0 flex-1 flex-col">
          <Tabs.List className="flex shrink-0 border-b px-5" aria-label="View">
            {["chat", "dashboard"].map((t) => (
              <Tabs.Trigger key={t} value={t} className="-mb-px min-h-12 flex-1 border-b-2 border-transparent text-muted capitalize data-[state=active]:border-ink data-[state=active]:text-ink">
                {t}
                {t === "dashboard" && pending && (
                  <span className="ml-2 inline-block size-2.5 rounded-full border-2 border-red align-middle">
                    <span className="sr-only">, decision needed</span>
                  </span>
                )}
              </Tabs.Trigger>
            ))}
          </Tabs.List>
          <SourceSheet claims={claims}>
            <Tabs.Content value="chat" className="min-h-0 flex-1">
              {left}
            </Tabs.Content>
            <Tabs.Content value="dashboard" className="min-h-0 flex-1 overflow-hidden">
              <h1 className="sr-only">Dashboard of this run</h1>
              {right}
            </Tabs.Content>
          </SourceSheet>
        </Tabs.Root>
      </main>
    );
  return (
    <main className="min-w-0 flex-1 overflow-hidden">
      <SourceSheet claims={claims}>
        <Group className="h-full" key={String(open)}>
          <Panel id="chat" defaultSize={open ? "36%" : "100%"} minSize="320px">
            {left}
          </Panel>
          {open && <Separator className="w-1.5 bg-transparent transition-colors duration-200 hover:bg-line focus-visible:bg-ink" aria-label="Width of the chat" />}
          {open && (
            <Panel id="paper" minSize="380px">
              {right}
            </Panel>
          )}
        </Group>
      </SourceSheet>
    </main>
  );
}
