import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Minus, X } from "lucide-react";
import { useRef, useState } from "react";
import { useNavigate } from "react-router";
import { api, ask, Fault } from "@/api/client";
import { imports, peerGroups } from "@/api/queries";
import { Button } from "@/components/ui/Button";
import { Field, Select, Toggle } from "@/components/ui/Field";
import { Stamp, Trouble } from "@/components/ui/States";
import { Card } from "../Bubble";
import { saveChat, useDraft } from "../chats";
import { type Company, type Form, formFields, likelyEmpty, missingFields } from "./profile";

interface Props {
  company: Company;
  form: Form;
  offlineAtFirst: boolean;
  onForm: () => void;
}

/** What is there, what is missing, and the start of the run. */
export function Ready({ company, form, offlineAtFirst, onForm }: Props) {
  const { question, patch, messages, reset } = useDraft();
  const { data: files } = useQuery(imports(company.company_id!));
  const [offline, setOffline] = useState(offlineAtFirst);
  const key = useRef("");
  const go = useNavigate();
  const store = useQueryClient();
  const start = useMutation({
    mutationFn: () => {
      // The same key is used again only when no answer arrived.
      key.current ||= crypto.randomUUID();
      return ask(
        api.POST("/runs", {
          body: { company_id: company.company_id!, depth: "full", seed: 7, offline, question: question || null },
          headers: { "Idempotency-Key": key.current },
        }),
      );
    },
    onError: (error) => {
      if (!(error instanceof Fault && error.code === "offline")) key.current = "";
    },
    onSuccess: async ({ run_id }) => {
      await saveChat(run_id, { before: messages, question, asked: [] });
      void store.invalidateQueries({ queryKey: ["runs"] });
      reset();
      void go(`/console/run/${run_id}`);
    },
  });
  const groups = useQuery(peerGroups);
  const change = useMutation({
    mutationFn: (group_id: string) => ask(api.POST("/companies", { body: { ...company, group_id } })),
    onSuccess: () => {
      for (const key of ["companies", "groups", "imports"]) void store.invalidateQueries({ queryKey: [key] });
    },
  });
  const needed = form.stages.find((s) => s.id === company.stage)?.required ?? [];
  const missing = missingFields(company, form);
  const labels = Object.fromEntries(formFields(form).map((f) => [f.id, f.label]));
  const empty = files ? likelyEmpty(company, form, files.imports, offline) : [];
  return (
    <Card>
      <div className="flex items-start justify-between gap-4">
        <h2 className="text-xl">{company.name}</h2>
        {company.synthetic && <Stamp />}
      </div>
      <ul className="mt-4 grid gap-x-6 gap-y-1 sm:grid-cols-2" aria-label="Needed fields">
        {needed.map((id) => {
          const gone = missing.includes(id);
          return (
            <li key={id} className={`flex items-center gap-2.5 ${gone ? "" : "text-muted"}`}>
              {gone ? <Minus size={16} aria-hidden /> : <Check size={16} aria-hidden />}
              {labels[id]}
              {gone && <span className="text-muted">missing</span>}
            </li>
          );
        })}
      </ul>
      {groups.data && (
        <div className="mt-5 border-t pt-4">
          <Field label="Peer group" hint="The company is compared only with the firms of this group">
            {(p) => (
              <Select {...p} value={company.group_id ?? ""} disabled={change.isPending || start.isPending} onChange={(e) => change.mutate(e.target.value)}>
                {!company.group_id && <option value="">Not chosen</option>}
                {groups.data.groups
                  .filter((g) => g.synthetic === !!company.synthetic)
                  .map((g) => (
                    <option key={g.group_id} value={g.group_id}>
                      {g.name} ({g.files} {g.files === 1 ? "file" : "files"})
                    </option>
                  ))}
              </Select>
            )}
          </Field>
          {change.error && <Trouble error={change.error} />}
        </div>
      )}
      {empty.length > 0 && (
        <div className="mt-5 border-t pt-4">
          <h3>These parts will probably stay empty</h3>
          <ul className="mt-1 text-muted">
            {empty.map((e) => (
              <li key={e.section}>
                {e.section}: {e.why}
              </li>
            ))}
          </ul>
        </div>
      )}
      {question && (
        <p className="mt-5 flex items-start justify-between gap-3 border-t pt-4">
          <span>
            <span className="block text-muted">The report will answer</span>
            {question}
          </span>
          <Button look="plain" fit="icon" aria-label="Remove the question" onClick={() => patch({ question: "" })} className="-mt-1">
            <X size={18} strokeWidth={1.5} aria-hidden />
          </Button>
        </p>
      )}
      <div className="mt-4 border-t pt-2">
        <Toggle label="Use stored data only, ask no outside source" checked={offline} onCheckedChange={setOffline} />
      </div>
      {start.error && (
        <div className="mt-3">
          <Trouble error={start.error} />
        </div>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Button look="main" onClick={() => start.mutate()} disabled={start.isPending || change.isPending}>
          {start.isPending ? "Starting" : "Start analysis"}
        </Button>
        <Button onClick={onForm}>Open the full form</Button>
      </div>
      <p className="mt-4 text-sm text-muted">A run takes from two to about twenty minutes. It asks for your decision three times, and it goes on when this page is closed.</p>
    </Card>
  );
}
