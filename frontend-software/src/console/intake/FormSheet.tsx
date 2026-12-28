import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { api, ask, Fault, type Problem } from "@/api/client";
import { intakeForm } from "@/api/queries";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Field";
import { Sheet } from "@/components/ui/Layer";
import { Loading, Trouble } from "@/components/ui/States";
import { type Company, CURRENCIES, EXTRA, faultOf, type Field as Spec, filledFields, type Form, formFields, lastYear, moneyUnitOf, periodsOf, SCALES, type Values, valuesOf, withValues } from "./profile";

interface Props {
  company: Company;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSaved: (companyId: string) => void;
}
const FORM = "company-form";
const WORDS: Record<string, string> = { operating: "Operating company", new_line: "Operating, with a new line planned", plan_only: "Plan only", standalone: "Standalone", consolidated: "Consolidated" };

export function FormSheet(props: Props) {
  const { data: form, error, refetch } = useQuery(intakeForm);
  const [busy, setBusy] = useState(false);
  return (
    <Sheet
      open={props.open}
      onOpenChange={props.onOpenChange}
      title={props.company.name || "Company form"}
      about="Empty fields stay unknown. The report says what is missing."
      wide
      foot={
        <Button look="main" type="submit" form={FORM} disabled={!form || busy}>
          {busy ? "Saving" : "Save the company"}
        </Button>
      }
    >
      {error ? <Trouble error={error} onRetry={() => void refetch()} /> : form ? <Pages {...props} form={form} onBusy={setBusy} /> : <Loading>Reading the form</Loading>}
    </Sheet>
  );
}

function Pages({ company, form, onOpenChange, onSaved, onBusy }: Props & { form: Form; onBusy: (busy: boolean) => void }) {
  const fields = formFields(form);
  const needed = form.stages.find((s) => s.id === company.stage)?.required ?? [];
  const pages = [
    { id: "needed", label: "Needed first", fields: fields.filter((f) => needed.includes(f.id)) },
    ...form.groups.map((g) => ({
      ...g,
      fields: [...g.fields, ...(g.id === "products" ? EXTRA : [])].sort((a, b) => Number(needed.includes(b.id)) - Number(needed.includes(a.id))),
    })),
  ];
  const [work, setWork] = useState(company);
  const [page, setPage] = useState(0);
  const [period, setPeriod] = useState(periodsOf(company)[0] ?? lastYear());
  const [unit, setUnit] = useState(moneyUnitOf(company));
  const [warnings, setWarnings] = useState<(Problem & { period?: string })[]>([]);
  const store = useQueryClient();

  const [shape] = useState(() =>
    z.record(z.string(), z.string()).superRefine((values, check) => {
      if (!values.name?.trim()) check.addIssue({ code: "custom", path: ["name"], message: "the company needs a name" });
      for (const f of fields) {
        const message = faultOf(f, values[f.id] ?? "");
        if (message) check.addIssue({ code: "custom", path: [f.id], message });
      }
    }),
  );
  const { register, handleSubmit, formState, getValues, reset, setError } = useForm<Values>({ resolver: zodResolver(shape), defaultValues: valuesOf(company, fields, period) });
  const show = (id: string) => {
    const at = pages.findIndex((p) => p.fields.some((f) => f.id === id));
    if (at >= 0 && !pages[page].fields.some((f) => f.id === id)) setPage(at);
  };
  const save = useMutation({
    mutationFn: (body: Company) => ask(api.POST("/companies", { body })),
    onMutate: () => onBusy(true),
    onSettled: () => onBusy(false),
    onSuccess: ({ company_id, warnings }) => {
      void store.invalidateQueries({ queryKey: ["companies"] });
      onSaved(company_id);
      setWork((w) => ({ ...w, company_id }));
      const found = warnings as unknown as Problem[];
      setWarnings(found);
      if (found.length) show(found[0].field ?? "");
      else onOpenChange(false);
    },
    onError: (error) => {
      if (!(error instanceof Fault)) return;
      for (const p of error.problems) if (p.field && fields.some((f) => f.id === p.field)) setError(p.field, { message: p.problem });
      if (error.problems[0]?.field) show(error.problems[0].field);
    },
  });
  const changeYear = (next: string) => {
    const kept = withValues(work, fields, period, unit, getValues());
    setWork(kept);
    setPeriod(next);
    reset(valuesOf(kept, fields, next));
  };
  const [draftYear, setDraftYear] = useState(period);
  const have = filledFields(work);
  const { label, fields: shown } = pages[page];
  const hasMoney = shown.some((f) => f.kind === "money");
  const [currency, scale = ""] = unit.split(" ");
  const errors = formState.errors;

  return (
    <form
      id={FORM}
      noValidate
      onSubmit={handleSubmit(
        (values) => save.mutate(withValues(work, fields, period, unit, values)),
        (faults) => show(Object.keys(faults)[0]),
      )}
      className="grid gap-6"
    >
      <nav aria-label="Parts of the form" className="flex flex-wrap gap-1.5">
        {pages.map((p, i) => {
          const full = p.fields.filter((f) => have.has(f.id)).length;
          return (
            <button
              key={p.id}
              type="button"
              onClick={() => setPage(i)}
              aria-current={i === page ? "step" : undefined}
              className="figures min-h-10 rounded-full border px-3.5 text-sm text-muted transition-colors duration-200 hover:border-ink hover:text-ink aria-[current=step]:border-ink aria-[current=step]:bg-ink aria-[current=step]:text-ground"
            >
              {p.label} {full}/{p.fields.length}
            </button>
          );
        })}
      </nav>
      <h3 className="text-2xl">{label}</h3>
      {save.error && !(save.error instanceof Fault && save.error.problems.some((p) => p.field && errors[p.field])) && <Trouble error={save.error} />}
      {warnings.length > 0 && <p role="status">Saved. The service asks you to check {warnings.length === 1 ? "one value" : `${warnings.length} values`}; a warning does not stop a run.</p>}
      {hasMoney && (
        <div className="grid gap-4 rounded-xl border p-4 sm:grid-cols-3">
          <Field label="Year" hint="Press Enter to change">
            {(p) => (
              <Input
                {...p}
                value={draftYear}
                onChange={(e) => setDraftYear(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key !== "Enter") return;
                  e.preventDefault();
                  if (draftYear.trim()) changeYear(draftYear.trim());
                }}
                onBlur={() => draftYear.trim() && draftYear.trim() !== period && changeYear(draftYear.trim())}
              />
            )}
          </Field>
          <Field label="Currency">
            {(p) => (
              <Select {...p} value={currency} onChange={(e) => setUnit(`${e.target.value} ${scale}`.trim())}>
                {CURRENCIES.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="In">
            {(p) => (
              <Select {...p} value={scale} onChange={(e) => setUnit(`${currency} ${e.target.value}`.trim())}>
                {SCALES.map((s) => (
                  <option key={s} value={s}>
                    {s || "single units"}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
      )}
      <div className="grid gap-x-5 gap-y-5 sm:grid-cols-2">
        {shown.map((f) => (
          <OneField
            key={f.id}
            spec={f}
            unit={f.kind === "money" ? unit : f.unit}
            needed={needed.includes(f.id)}
            error={errors[f.id]?.message as string | undefined}
            warning={warnings.find((w) => w.field === f.id && (!w.period || w.period === period))?.problem}
            props={register(f.id)}
          />
        ))}
      </div>
      <div className="flex justify-between">
        <Button look="plain" fit="tight" disabled={!page} onClick={() => setPage(page - 1)}>
          Back
        </Button>
        {page < pages.length - 1 && <Button onClick={() => setPage(page + 1)}>Next: {pages[page + 1].label}</Button>}
      </div>
    </form>
  );
}

function OneField({ spec, unit, needed, error, warning, props }: { spec: Spec; unit: string | null; needed: boolean; error?: string; warning?: string; props: object }) {
  const { kind, options, label } = spec;
  const choices = kind === "choice" ? options.map((o) => ({ value: o, text: WORDS[o] ?? o })) : kind === "flag" ? [{ value: "yes", text: "Yes" }, { value: "no", text: "No" }] : null;
  return (
    <Field label={label} required={needed} error={error} warning={warning} hint={kind === "list" ? "Separate with commas" : (unit ?? undefined)}>
      {(p) =>
        choices ? (
          <Select {...p} {...props}>
            {spec.id !== "stage" && <option value="">Not given</option>}
            {choices.map((c) => (
              <option key={c.value} value={c.value}>
                {c.text}
              </option>
            ))}
          </Select>
        ) : (
          <Input {...p} {...props} className="figures" inputMode={["money", "number", "percent"].includes(kind) && !spec.signed ? "decimal" : undefined} />
        )
      }
    </Field>
  );
}
