import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, ask } from "@/api/client";
import { companies } from "@/api/queries";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select, Tick } from "@/components/ui/Field";
import { Loading, Trouble } from "@/components/ui/States";
import { Card } from "../Bubble";
import type { Stage } from "./profile";

export const STAGES: Record<Stage, string> = {
  operating: "It is running",
  new_line: "It is running and plans a new line",
  plan_only: "It is only a plan so far",
};
interface Props {
  stage: Stage;
  onPick: (id: string, name: string) => void;
}

/** A saved company, or a new one with only its name. */
export function CompanyPick({ stage: first, onPick }: Props) {
  const { data, error, refetch } = useQuery(companies);
  const [fresh, setFresh] = useState(false);
  const [name, setName] = useState("");
  const [stage, setStage] = useState(first);
  const [business, setBusiness] = useState("");
  const [invented, setInvented] = useState(false);
  const store = useQueryClient();
  const save = useMutation({
    mutationFn: () => ask(api.POST("/companies", { body: { name: name.trim(), stage, synthetic: invented, attributes: { business } } })),
    onSuccess: ({ company_id }) => {
      void store.invalidateQueries({ queryKey: ["companies"] });
      onPick(company_id, name.trim());
    },
  });
  if (error) return <Trouble error={error} onRetry={() => void refetch()} />;
  if (!data) return <Loading>Reading the saved companies</Loading>;
  const show = fresh || !data.companies.length;
  return (
    <Card>
      <h2 className="text-xl">Which company is it about?</h2>
      {data.companies.length > 0 && (
        <ul className="mt-4 max-h-72 overflow-y-auto">
          {data.companies.map((c) => (
            <li key={c.company_id} className="border-t">
              <button type="button" onClick={() => onPick(c.company_id, c.name)} className="flex min-h-12 w-full items-center gap-3 py-2 text-left transition-colors duration-200 hover:text-muted">
                <span className="mr-auto">{c.name}</span>
                {c.synthetic && <span className="shrink-0 text-sm text-muted">synthetic</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
      {!show ? (
        <Button className="mt-4" onClick={() => setFresh(true)}>
          A new company
        </Button>
      ) : (
        <form
          className="mt-4 grid gap-4 border-t pt-5"
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim() && business) save.mutate();
          }}
        >
          <Field label="Name of the company">{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />}</Field>
          <Field label="What does it sell?" hint="The form then asks only for figures that fit">
            {(p) => (
              <Select {...p} value={business} onChange={(e) => setBusiness(e.target.value)}>
                <option value="">Choose one</option>
                <option value="goods">Goods that it makes or trades</option>
                <option value="services">Software or services</option>
              </Select>
            )}
          </Field>
          <Field label="Where does it stand?">
            {(p) => (
              <Select {...p} value={stage} onChange={(e) => setStage(e.target.value as Stage)}>
                {Object.entries(STAGES).map(([id, text]) => (
                  <option key={id} value={id}>
                    {text}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Tick label="This is invented test data. It cannot be changed later." checked={invented} onCheckedChange={(v) => setInvented(v === true)} />
          {save.error && <Trouble error={save.error} />}
          <Button type="submit" disabled={!name.trim() || !business || save.isPending} className="justify-self-start">
            {save.isPending ? "Saving" : "Save and go on"}
          </Button>
        </form>
      )}
    </Card>
  );
}
