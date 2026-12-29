import { useMutation, useQuery } from "@tanstack/react-query";
import { CircleAlert, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router";
import { api, ask, Fault, type Schemas } from "@/api/client";
import type { ReportBlock } from "@/api/events";
import { type Answer, report as reportQuery } from "@/api/queries";
import { Button } from "@/components/ui/Button";
import { Loading, Trouble } from "@/components/ui/States";
import { Card, You } from "../Bubble";
import type { Asked, RunChat } from "../chats";
import { placeOf } from "../report/model";
import { ClaimMark } from "../report/Sentences";
import { useSource } from "./SourceSheet";

type Change = (edit: (chat: RunChat) => RunChat) => void;
interface Links {
  blocks: ReportBlock[];
  onClaim: (claim: string) => void;
}

/** The run that the service proposes when the report cannot answer. */
function NewRun({ proposal }: { proposal: NonNullable<Answer["proposal"]> }) {
  const go = useNavigate();
  const key = useRef("");
  const { reason, request } = proposal as unknown as { reason: string; request: Schemas["RunRequest"] };
  const start = useMutation({
    mutationFn: () => {
      key.current ||= crypto.randomUUID();
      return ask(api.POST("/runs", { body: request, headers: { "Idempotency-Key": key.current } }));
    },
    onSuccess: ({ run_id }) => void go(`/console/run/${run_id}`),
  });
  return (
    <Card>
      <h3>This needs a new run</h3>
      <p className="mt-1 text-muted">{reason}</p>
      {start.error && (
        <div className="mt-3">
          <Trouble error={start.error} />
        </div>
      )}
      <Button className="mt-4" disabled={start.isPending} onClick={() => start.mutate()}>
        {start.isPending ? "Starting" : "Start this run"}
      </Button>
    </Card>
  );
}

function Said({ answer, blocks, onClaim }: { answer: Answer } & Links) {
  const source = useSource();
  const open = (claim: string) => (placeOf(blocks, claim) ? onClaim(claim) : source.claims([claim]));
  return (
    <div className="grid gap-4">
      {answer.message && <p>{answer.message}</p>}
      {answer.sentences.length > 0 ? (
        <p>
          {answer.sentences.map((s, i) => (
            <span key={i}>
              {s.text}
              {s.claims.map((c) => (
                <ClaimMark key={c} claim={c} onClick={() => open(c)} />
              ))}{" "}
            </span>
          ))}
        </p>
      ) : (
        !answer.needs_new_run && !answer.message && <p>The checked findings of this report do not answer this.</p>
      )}
      {answer.needs_new_run && answer.proposal && <NewRun proposal={answer.proposal} />}
    </div>
  );
}

interface Props extends Links {
  runId: string;
  chat: RunChat;
  change: Change;
  finished: boolean;
}

const patch = (chat: RunChat, id: string, edit: Partial<Asked>): RunChat => ({ ...chat, asked: chat.asked.map((a) => (a.id === id ? { ...a, ...edit } : a)) });

/** Questions about the report, one after the other; early ones wait for it. */
export function FollowUp({ runId, chat, change, finished, ...links }: Props) {
  const report = useQuery({ ...reportQuery(runId), enabled: finished });
  const next = finished && !chat.asked.some((a) => a.state === "asking") ? chat.asked.find((a) => a.state === "waiting") : undefined;
  useEffect(() => {
    if (!next) return;
    change((c) => patch(c, next.id, { state: "asking" }));
    ask(api.POST("/runs/{run_id}/questions", { params: { path: { run_id: runId } }, body: { question: next.question } })).then(
      (answer) => change((c) => patch(c, next.id, { state: "done", answer })),
      (error) => change((c) => patch(c, next.id, { state: "failed", fault: error instanceof Fault && error.code === "offline" ? "The service did not answer." : String(error?.message ?? error) })),
    );
    // Each question is sent once, when it becomes the next one.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [next?.id]);
  const first = report.data?.answer;
  const last = chat.asked.at(-1);
  const place = useRef<HTMLDivElement>(null);
  const fresh = useRef(false);
  // The chat follows a new question and its answer, but not old ones after a reload.
  useEffect(() => {
    const open = last?.state === "waiting" || last?.state === "asking";
    if (open || fresh.current) place.current?.scrollIntoView({ block: "start" });
    fresh.current = open;
  }, [last?.id, last?.state]);
  return (
    <>
      {first && (
        <>
          <You>{first.question}</You>
          <Said answer={first} {...links} />
        </>
      )}
      {chat.asked.map((a) => (
        <div key={a.id} ref={a === last ? place : undefined} className="grid scroll-mt-6 gap-4">
          <You>{a.question}</You>
          {a.state === "waiting" && (
            <p className="flex items-center justify-between gap-3 text-muted">
              Waiting for the report
              <Button look="plain" fit="tight" onClick={() => change((c) => ({ ...c, asked: c.asked.filter((x) => x.id !== a.id) }))}>
                <X size={16} strokeWidth={1.5} aria-hidden />
                Remove
              </Button>
            </p>
          )}
          {a.state === "asking" && <Loading>Looking through the checked findings</Loading>}
          {a.state === "done" && a.answer && <Said answer={a.answer} {...links} />}
          {a.state === "failed" && (
            <p className="flex flex-wrap items-center gap-2.5" role="alert">
              <CircleAlert size={18} className="shrink-0 text-red" aria-hidden />
              Error: {a.fault}
              <Button onClick={() => change((c) => patch(c, a.id, { state: "waiting", fault: undefined }))}>Ask again</Button>
            </p>
          )}
        </div>
      ))}
    </>
  );
}
