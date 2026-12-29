import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { ReportBlock } from "@/api/events";
import { company as companyQuery, intakeForm } from "@/api/queries";
import { Button } from "@/components/ui/Button";
import { Stamp, Trouble } from "@/components/ui/States";
import type { RunChat } from "../chats";
import { formFields } from "../intake/profile";
import { Report } from "../report/Report";
import { Tape } from "../Tape";
import type { Run } from "./useRun";
import { useLabels } from "./ScopeGate";

/** The figures that the user gave, exactly as they were saved. */
function Submitted({ companyId }: { companyId: string }) {
  const [all, setAll] = useState(false);
  const saved = useQuery(companyQuery(companyId));
  const form = useQuery(intakeForm);
  if (saved.error) return <Trouble error={saved.error} onRetry={() => void saved.refetch()} />;
  if (!saved.data) return null;
  const { figures = [], version } = saved.data;
  const labels = Object.fromEntries((form.data ? formFields(form.data) : []).map((f) => [f.id, f.label]));
  const years = [...new Set(figures.map((f) => f.period))].sort().reverse();
  const first = form.data?.stages.find((s) => s.id === saved.data.stage)?.required ?? [];
  const rank = (id: string) => (first.includes(id) ? first.indexOf(id) : 99);
  const mine = figures.filter((f) => f.period === years[0]).sort((a, b) => rank(a.field_id) - rank(b.field_id));
  const shown = all ? mine : mine.slice(0, 6);
  if (!mine.length) return null;
  return (
    <section className="rounded-card border bg-surface p-5 md:p-7" aria-label="Submitted figures">
      <h3 className="text-xl">Submitted figures</h3>
      <p className="figures text-muted">
        {years[0]}, as saved in version {version} of the company
      </p>
      <dl className="figures mt-4 grid grid-cols-2 gap-x-6 gap-y-4 xl:grid-cols-3">
        {shown.map((f) => (
          <div key={f.field_id} className="border-t pt-2.5">
            <dt className="text-muted">{labels[f.field_id] ?? f.field_id.replaceAll("_", " ")}</dt>
            <dd>
              <span className="text-2xl">{String(f.value)}</span> <span className="text-muted">{f.unit}</span>
            </dd>
          </div>
        ))}
      </dl>
      {mine.length > 6 && (
        <Button look="plain" fit="tight" className="mt-3 -ml-2.5" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${mine.length}`}
        </Button>
      )}
    </section>
  );
}

function Known({ seen }: { seen: NonNullable<RunChat["seen"]> }) {
  const label = useLabels();
  const { scope, peers } = seen;
  const firms = peers?.peers.filter((p) => p.decision === "include") ?? [];
  return (
    <>
      {scope?.scope && (
        <section className="rounded-card border bg-surface p-5 md:p-7" aria-label="Scope">
          <h3 className="text-xl">Scope</h3>
          <p>{scope.scope.product}</p>
          <p className="figures mt-1 text-muted">{scope.scope.codes.map((c) => `${c.system} ${c.code}`).join(", ")}</p>
          {scope.variables && (
            <p className="mt-3 border-t pt-3 text-muted">
              Compared by {scope.variables.inputs.map(label).join(", ")} against {scope.variables.outputs.map(label).join(", ")}
            </p>
          )}
        </section>
      )}
      {firms.length > 0 && (
        <section className="rounded-card border bg-surface p-5 md:p-7" aria-label="Peers">
          <h3 className="text-xl">Peers</h3>
          <p className="figures text-muted">{firms.length} firms</p>
          <ul className="mt-3 flex flex-wrap gap-2">
            {firms.map((p) => (
              <li key={p.firm_id} className="rounded-full border px-3.5 py-1">
                {p.name}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

interface FinishedProps {
  run: Run;
  runId: string;
  chat: RunChat;
  blocks: ReportBlock[];
  wanted: { claim: string; turn: number } | null;
  draft: boolean;
}

/** The report, with the record of the run one click away. */
export function Finished({ run, runId, chat, blocks, wanted, draft }: FinishedProps) {
  // A claim that is clicked later brings the report back.
  const [record, setRecord] = useState<number | null>(null);
  const turn = wanted?.turn ?? 0;
  const { data } = useQuery(companyQuery(run.state.data?.company_id ?? ""));
  if (record !== null && turn <= record)
    return (
      <div className="grid gap-5">
        <Button className="justify-self-start" onClick={() => setRecord(null)}>
          Back to the report
        </Button>
        <Working run={run} chat={chat} />
      </div>
    );
  return (
    <Report
      runId={runId}
      name={data?.name ?? "Report"}
      blocks={blocks}
      wanted={wanted}
      draft={draft}
      companyId={run.state.data?.company_id}
      extra={
        <Button look="plain" onClick={() => setRecord(turn)}>
          Record of the run
        </Button>
      }
    />
  );
}

/** What is true while a run works. It shows no drawing that looks like a result. */
export function Working({ run, chat }: { run: Run; chat: RunChat }) {
  const { data } = run.state;
  const saved = useQuery(companyQuery(data?.company_id ?? ""));
  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-2xl [overflow-wrap:anywhere]">{saved.data?.name ?? "Analysis"}</h2>
        {saved.data?.synthetic && <Stamp />}
      </div>
      <Tape events={run.events} />
      {data && <Submitted companyId={data.company_id} />}
      {chat.seen && <Known seen={{ scope: run.pending?.gate === "C1" ? undefined : chat.seen.scope, peers: run.pending?.gate === "C2" ? undefined : chat.seen.peers }} />}
    </div>
  );
}
