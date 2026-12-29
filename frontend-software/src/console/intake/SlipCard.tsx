import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, ask } from "@/api/client";
import { company as companyQuery } from "@/api/queries";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Field";
import { Trouble } from "@/components/ui/States";
import { Card } from "../Bubble";
import { type Slip, useDraft } from "../chats";
import { CURRENCIES, faultOf, type Form, formFields, lastYear, periodsOf, SCALES, toDraft, withValues } from "./profile";

/** One value that the service read in the user's words; nothing is saved before Confirm. */
export function SlipCard({ slip, form, companyId }: { slip: Slip; form: Form; companyId: string }) {
  const { editSlip, say } = useDraft();
  const store = useQueryClient();
  const fields = formFields(form);
  const spec = fields.find((f) => f.id === slip.field_id);
  const money = spec?.kind === "money";
  const [edit, setEdit] = useState(false);
  const [value, setValue] = useState(slip.value);
  const [unit, setUnit] = useState(slip.unit ?? "");
  const [typed, setYear] = useState<string>();
  const company = useQuery(companyQuery(companyId));
  // The year of the words comes first, then the newest year that the company already has.
  const year = typed ?? slip.period ?? (company.data && periodsOf(toDraft(company.data, companyId))[0]) ?? lastYear();
  // Some figures without money are kept by year too, when a statement gave them so.
  const yearly = money || (company.data?.figures ?? []).some((f) => f.field_id === slip.field_id);
  const fault = spec && faultOf(spec, value);
  const save = useMutation({
    mutationFn: async () => {
      const saved = await ask(api.GET("/companies/{company_id}", { params: { path: { company_id: companyId } } }));
      return ask(api.POST("/companies", { body: withValues(toDraft(saved, companyId), [spec!], year.trim(), unit, { [slip.field_id]: value }) }));
    },
    onSuccess: ({ warnings }) => {
      editSlip(slip.id, { state: "saved", value, unit: unit || null, period: yearly ? year.trim() : null });
      void store.invalidateQueries({ queryKey: ["companies"] });
      const mine = (warnings as { field?: string; problem?: string }[]).find((w) => w.field === slip.field_id);
      if (mine) say({ kind: "agent", text: `Please check ${slip.label.toLowerCase()}: it ${mine.problem}. It is saved.` });
    },
  });
  if (!spec) return null;
  if (slip.state !== "open")
    return (
      <p className="figures flex flex-wrap gap-x-3 rounded-card border px-5 py-3 text-muted">
        <span>{slip.label}</span>
        <span className="text-ink">
          {slip.value} {slip.unit}
          {slip.state === "saved" && slip.period && `, ${slip.period}`}
        </span>
        <span className="ml-auto">{slip.state === "saved" ? "Saved" : "Left out"}</span>
      </p>
    );
  return (
    <Card>
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h3>{slip.label}</h3>
        {!edit && (
          <p className="figures text-xl">
            {value} {unit}
            {yearly && <span className="text-muted">, {year}</span>}
          </p>
        )}
      </div>
      <p className="mt-1 text-muted">Your words: “{slip.quote}”</p>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        {edit && (
          <Field label="Value" error={fault}>
            {(p) => <Input {...p} value={value} onChange={(e) => setValue(e.target.value)} />}
          </Field>
        )}
        {money && (slip.unit_missing || edit) && (
          <Field label="Unit" warning={slip.unit_missing && !unit ? "you gave no unit" : undefined}>
            {(p) => (
              <Select {...p} value={unit} onChange={(e) => setUnit(e.target.value)}>
                <option value="">Choose a unit</option>
                {CURRENCIES.flatMap((c) => SCALES.map((s) => `${c} ${s}`.trim())).map((u) => (
                  <option key={u}>{u}</option>
                ))}
              </Select>
            )}
          </Field>
        )}
        {yearly && (
          <Field label="Year" hint={!typed && !slip.period ? "You named no year, so please check it" : undefined}>{(p) => <Input {...p} value={year} onChange={(e) => setYear(e.target.value)} />}</Field>
        )}
      </div>
      {save.error && (
        <div className="mt-4">
          <Trouble error={save.error} />
        </div>
      )}
      <div className="mt-5 flex flex-wrap gap-2.5">
        <Button disabled={!!fault || !value.trim() || (money && !unit) || (yearly && !year.trim()) || save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? "Saving" : "Confirm"}
        </Button>
        {!edit && (
          <Button look="plain" fit="tight" onClick={() => setEdit(true)}>
            Edit
          </Button>
        )}
        <Button look="plain" fit="tight" onClick={() => editSlip(slip.id, { state: "dropped" })}>
          Leave it out
        </Button>
      </div>
    </Card>
  );
}

