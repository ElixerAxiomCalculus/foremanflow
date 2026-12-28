import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert } from "lucide-react";
import { useState } from "react";
import { api, ask, Fault, type Schemas } from "@/api/client";
import { companies, reviews, useNames } from "@/api/queries";
import { Button } from "@/components/ui/Button";
import { Choice, Field, Input, Select } from "@/components/ui/Field";
import { Empty, Loading, Stamp, Trouble } from "@/components/ui/States";
import { SourceSheet, useSource } from "./run/SourceSheet";
import { day } from "./words";

type Item = Schemas["ReviewItem"];
const KINDS: Record<string, string> = {
  document_type: "Type of a document",
  scan: "Scan that is hard to read",
  failure: "Agent that could not finish",
  quality: "Figure that failed a check",
  row_match: "Line that may be another figure",
  entity: "Two names that may be one firm",
  conflict: "Sources that disagree",
};
const DONE: Record<string, string> = { accepted: "Accepted", corrected: "Corrected", rejected: "Rejected" };
const isId = (v: unknown): v is string => typeof v === "string" && v.length > 20 && !v.includes(" ");

/** Stored figures that the question is about. */
function recordsOf(payload: Record<string, unknown> = {}): string[] {
  const { observation_id, observations } = payload;
  return [observation_id, ...(Array.isArray(observations) ? observations : [])].filter(isId);
}

function One({ item, names }: { item: Item; names: Record<string, string> }) {
  const store = useQueryClient();
  const source = useSource();
  const [value, setValue] = useState<string | null>(null);
  const number = isId(item.payload?.observation_id);
  const send = useMutation({
    mutationFn: (body: { decision: "accept" | "reject" } | { decision: "correct"; correction: { value: string } }) =>
      ask(api.POST("/reviews/{item_id}", { params: { path: { item_id: item.id! } }, body: { ...body, actor: "user" } })),
    onSuccess: () => store.invalidateQueries({ queryKey: ["reviews"] }),
    onError: (error) => {
      if (error instanceof Fault && error.code === "out_of_order") void store.invalidateQueries({ queryKey: ["reviews"] });
    },
  });
  const records = recordsOf(item.payload);
  const facts = Object.entries(item.payload ?? {}).filter(([, v]) => ["string", "number"].includes(typeof v) && !isId(v) && v !== "");
  const fixed = (item.decision as { correction?: { value?: string } } | undefined)?.correction?.value;
  const open = item.status === "open";
  return (
    <li className="rounded-card border bg-surface p-5 md:p-7">
      <p className="flex flex-wrap justify-between gap-x-4 text-muted">
        <span>{KINDS[item.kind] ?? item.kind}</span>
        <span className="figures">{item.created_at && day(item.created_at)}</span>
      </p>
      <h2 className="mt-1 text-xl [overflow-wrap:anywhere]">{item.question}</h2>
      <p className="mt-1 text-muted [overflow-wrap:anywhere]">
        {item.subject} · asked by {names[item.raised_by] ?? item.raised_by}
      </p>
      {facts.length > 0 && (
        <dl className="figures mt-3 flex flex-wrap gap-x-6 gap-y-1">
          {facts.map(([k, v]) => (
            <div key={k} className="flex gap-2 [overflow-wrap:anywhere]">
              <dt className="text-muted">{k.replaceAll("_", " ")}</dt>
              <dd>{String(v)}</dd>
            </div>
          ))}
        </dl>
      )}
      {records.length > 0 && (
        <p className="mt-2 flex flex-wrap">
          {records.map((id, i) => (
            <Button key={id} look="plain" fit="tight" className="figures -ml-2.5 mr-3 underline underline-offset-4" onClick={() => source.record(id)}>
              {records.length > 1 ? `Stored figure ${i + 1}` : "Stored figure"}
            </Button>
          ))}
        </p>
      )}
      {send.error && (
        <div className="mt-4">
          <Trouble error={send.error} />
        </div>
      )}
      {!open && (
        <p className="mt-4 border-t pt-3">
          {DONE[item.status ?? ""] ?? item.status}
          {fixed && `: ${fixed}`}
        </p>
      )}
      {open && value === null && (
        <div className="mt-5 flex flex-wrap gap-3">
          <Button disabled={send.isPending} onClick={() => send.mutate({ decision: "accept" })}>
            Accept
          </Button>
          <Button disabled={send.isPending} onClick={() => setValue("")}>
            Correct
          </Button>
          <Button disabled={send.isPending} onClick={() => send.mutate({ decision: "reject" })}>
            Reject
          </Button>
        </div>
      )}
      {open && value !== null && (
        <form
          className="mt-5 grid max-w-md gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            send.mutate({ decision: "correct", correction: { value: value.trim() } });
          }}
        >
          <Field label="Right value" hint={number ? "A number, in the unit of the stored figure" : "A few words"}>
            {(p) => <Input {...p} value={value} inputMode={number ? "decimal" : undefined} onChange={(e) => setValue(e.target.value)} />}
          </Field>
          <div className="flex gap-3">
            <Button look="main" type="submit" disabled={!value.trim() || send.isPending}>
              Save the correction
            </Button>
            <Button look="plain" onClick={() => setValue(null)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
    </li>
  );
}

export default function Reviews() {
  const firms = useQuery(companies);
  const names = useNames();
  const [chosen, setChosen] = useState("");
  const [status, setStatus] = useState<"open" | "all">("open");
  const id = chosen || firms.data?.companies[0]?.company_id || "";
  const list = useQuery(reviews(id, status));
  const firm = firms.data?.companies.find((c) => c.company_id === id);
  return (
    <SourceSheet claims={{}}>
      <main className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto grid max-w-[960px] gap-6 px-5 py-8 md:py-12">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <h1 className="text-3xl">Reviews</h1>
            {firm?.synthetic && <Stamp />}
          </div>
          <p className="max-w-prose text-muted">Points where an agent was not sure. A decision is final. A finished report does not change.</p>
          {firms.error && <Trouble error={firms.error} onRetry={() => void firms.refetch()} />}
          {firms.isPending && <Loading>Reading the companies</Loading>}
          {firms.data && !firms.data.companies.length && <Empty title="No company yet">Reviews appear after the first run of a company.</Empty>}
          {id && (
            <div className="flex flex-wrap items-end justify-between gap-4">
              <Field label="Company">
                {(p) => (
                  <Select {...p} className="w-[min(420px,calc(100vw-40px))]" value={id} onChange={(e) => setChosen(e.target.value)}>
                    {firms.data?.companies.map((c) => (
                      <option key={c.company_id} value={c.company_id}>
                        {c.name}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
              <Choice
                label="Which reviews"
                value={status}
                options={[
                  { value: "open", label: "Open" },
                  { value: "all", label: "All" },
                ]}
                onChange={setStatus}
              />
            </div>
          )}
          {list.error && <Trouble error={list.error} onRetry={() => void list.refetch()} />}
          {id && list.isPending && <Loading>Reading the reviews</Loading>}
          {list.data && (
            <>
              <p role="status" className="figures flex items-center gap-2.5">
                {list.data.open > 0 && <CircleAlert size={18} strokeWidth={1.5} aria-hidden />}
                {list.data.open === 0 ? "Nothing is open." : list.data.open === 1 ? "One point is open." : `${list.data.open} points are open.`}
              </p>
              {list.data.items.length > 0 && (
                <ul className="grid gap-5">
                  {list.data.items.map((i) => (
                    <One key={i.id} item={i} names={names} />
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
      </main>
    </SourceSheet>
  );
}
