import { useQuery } from "@tanstack/react-query";
import { CircleAlert, Plus, X } from "lucide-react";
import { useMemo, useState } from "react";
import { intakeForm } from "@/api/queries";
import { plain } from "@/charts/shared";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select, Tick } from "@/components/ui/Field";
import type { GateNote } from "../chats";
import { formFields } from "../intake/profile";
import { GateFrame, Hint } from "./GateFrame";
import { type Code, type Scope, scopeDraft, scopeEdits } from "./gates";

const INPUTS = ["materials_cost", "employee_cost", "net_fixed_assets", "power_fuel", "other_expenses"];
const OUTPUTS = ["net_sales", "operating_profit"];
const SYSTEMS = ["NIC", "HS", "NAICS", "CPC"];
/** What the program can do for an industry; the report says the same. */
export const SUPPORTED = "The cost comparison works for any industry with a good peer file. The technology part and the industry codes exist only for bearings and some manufacturers, so the technology part will stay empty here.";
const wordsOf = (id: string) => id.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());

export function useLabels() {
  const { data } = useQuery(intakeForm);
  const labels = useMemo(() => Object.fromEntries((data ? formFields(data) : []).map((f) => [f.id, f.label])), [data]);
  return (id: string) => labels[id] ?? wordsOf(id);
}

function Codes({ codes, onChange }: { codes: Code[]; onChange: (codes: Code[]) => void }) {
  const [adding, setAdding] = useState<Code | null>(null);
  const ready = adding && adding.code.trim() && adding.description.trim();
  return (
    <div>
      <h3 className="text-lg">Industry codes</h3>
      <ul className="mt-2">
        {codes.map((c, i) => (
          <li key={`${c.system}${c.code}${i}`} className="figures grid grid-cols-[1fr_auto] items-center gap-x-4 border-t py-1 sm:grid-cols-[112px_1fr_auto]">
            <span>
              {c.system} {c.code}
            </span>
            <span className="min-w-0 py-1 text-muted max-sm:row-start-2">{c.description}</span>
            <Button look="plain" fit="icon" className="max-sm:row-span-2" aria-label={`Remove ${c.system} ${c.code}`} onClick={() => onChange(codes.filter((_, at) => at !== i))}>
              <X size={17} strokeWidth={1.5} aria-hidden />
            </Button>
          </li>
        ))}
        {!codes.length && <li className="border-t py-3 text-muted">No code is set.</li>}
      </ul>
      {adding ? (
        <div className="grid items-start gap-3 border-t pt-4 sm:grid-cols-[120px_140px_1fr]">
          <Field label="System">
            {(p) => (
              <Select {...p} value={adding.system} onChange={(e) => setAdding({ ...adding, system: e.target.value })}>
                {SYSTEMS.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Code">{(p) => <Input {...p} value={adding.code} onChange={(e) => setAdding({ ...adding, code: e.target.value })} />}</Field>
          <Field label="Description">{(p) => <Input {...p} value={adding.description} onChange={(e) => setAdding({ ...adding, description: e.target.value })} />}</Field>
          <div className="flex gap-3 sm:col-span-3">
            <Button
              disabled={!ready}
              onClick={() => {
                onChange([...codes, { ...adding, code: adding.code.trim(), description: adding.description.trim() }]);
                setAdding(null);
              }}
            >
              Add this code
            </Button>
            <Button look="plain" onClick={() => setAdding(null)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <Button className="mt-2" onClick={() => setAdding({ system: "NIC", code: "", description: "", score: 1 })}>
          <Plus size={17} strokeWidth={1.5} aria-hidden />
          Add a code
        </Button>
      )}
    </div>
  );
}

interface PickProps {
  title: string;
  usual: string[];
  chosen: string[];
  other: string[];
  facts: Scope["variables"];
  onChange: (ids: string[]) => void;
}

/** How many of the stored years of the firms have a figure, in words. */
function known(share?: number) {
  if (share == null) return "It is not known how many firms have this figure";
  if (share >= 1) return "All firms have this figure";
  if (share <= 0) return "No firm has this figure";
  return `About ${Math.max(1, Math.min(99, Math.round(share * 100)))} percent of the yearly figures are there`;
}

function Pick({ title, usual, chosen, other, facts, onChange }: PickProps) {
  const label = useLabels();
  const [all] = useState(() => [...new Set([...usual, ...chosen])]);
  const [details, setDetails] = useState(false);
  return (
    <fieldset>
      <legend className="text-lg">{title}</legend>
      <ul className="mt-2">
        {all.map((id) => {
          const share = facts?.availability[id];
          const vif = facts?.vif[id];
          return (
            <li key={id} className="border-t pt-1 pb-2">
              <Tick
                label={label(id)}
                checked={chosen.includes(id)}
                disabled={other.includes(id)}
                onCheckedChange={(on) => onChange(on ? [...chosen, id] : chosen.filter((c) => c !== id))}
              />
              <p className="figures pl-9 text-muted">{known(share)}</p>
              {details && (
                <p className="figures pl-9 text-muted">
                  Share of firm-years with this figure: {share == null ? "unknown" : plain(share)}
                  {vif != null && `. Overlap with the other inputs (variance inflation factor): ${plain(vif)}`}
                </p>
              )}
              {facts?.dropped[id] && <p className="pl-9 text-muted">Left out by the agent: {facts.dropped[id]}</p>}
            </li>
          );
        })}
      </ul>
      <Button look="plain" fit="tight" className="-ml-2.5 underline underline-offset-4" aria-expanded={details} onClick={() => setDetails(!details)}>
        {details ? "Hide details" : "Details"}
      </Button>
    </fieldset>
  );
}

export function ScopeGate({ runId, pending, onDone }: { runId: string; pending: Scope; onDone: (note: GateNote) => void }) {
  const [draft, setDraft] = useState(() => scopeDraft(pending));
  const put = (change: Partial<typeof draft>) => setDraft({ ...draft, ...change });
  const { scope, variables } = pending;
  const stop = !draft.product.trim() ? "Name the product first." : !draft.inputs.length ? "Choose an input first." : !draft.outputs.length ? "Choose an output first." : undefined;
  return (
    <GateFrame runId={runId} gate="C1" edits={{ ...scopeEdits(pending, draft) }} stop={stop} yes="Approve" onDone={onDone}>
      {(pending.code_note ?? (scope?.decision === "review" ? "review" : null)) && (
        <p className="flex gap-2.5">
          <CircleAlert size={18} className="mt-1 shrink-0 text-red" aria-hidden />
          <span>
            {pending.code_note ?? "The agent is not sure about these codes."} {draft.codes.length ? "Please check them." : "You can add one, or go on without it."}
          </span>
        </p>
      )}
      {pending.technology_covered === false && <Hint>{SUPPORTED}</Hint>}
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Product">{(p) => <Input {...p} value={draft.product} onChange={(e) => put({ product: e.target.value })} />}</Field>
        <dl className="grid content-end gap-1">
          {scope?.process && (
            <div>
              <dt className="inline text-muted">Process: </dt>
              <dd className="inline">{scope.process}</dd>
            </div>
          )}
          {scope?.market && (
            <div>
              <dt className="inline text-muted">Market: </dt>
              <dd className="inline">{scope.market}</dd>
            </div>
          )}
        </dl>
      </div>
      <Codes codes={draft.codes} onChange={(codes) => put({ codes })} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Pick title="Inputs" usual={INPUTS} chosen={draft.inputs} other={draft.outputs} facts={variables} onChange={(inputs) => put({ inputs })} />
        <Pick title="Outputs" usual={OUTPUTS} chosen={draft.outputs} other={draft.inputs} facts={variables} onChange={(outputs) => put({ outputs })} />
      </div>
      <div className="grid gap-2">
        {variables?.warnings.map((w) => <Hint key={w}>{w}</Hint>)}
        {(!pending.codes_reviewed || !pending.thresholds_calibrated) && <Hint>Code tables and limits are starting values that nobody has reviewed for your industry yet.</Hint>}
      </div>
    </GateFrame>
  );
}
