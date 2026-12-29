import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { type Schemas, sendFile } from "@/api/client";
import { company as companyQuery, peerGroups } from "@/api/queries";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Field";
import { Trouble } from "@/components/ui/States";
import { chosen, groupId, GroupPick, NO_GROUP } from "./GroupPick";
import { FILE_KINDS } from "./kinds";

export type Sent = Schemas["ImportSaved"] & { name: string; private: boolean };
interface Props {
  companyId?: string;
  onSent: (sent: Sent) => void;
}

/** Asks what a file is before it is sent. */
export function FileForm({ companyId, onSent }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [kind, setKind] = useState("");
  const [firm, setFirm] = useState("");
  const [period, setPeriod] = useState("");
  const [group, setGroup] = useState(NO_GROUP);
  const company = useQuery(companyQuery(companyId ?? ""));
  const groups = useQuery(peerGroups);
  const groupName = groups.data?.groups.find((g) => g.group_id === company.data?.group_id)?.name;
  const store = useQueryClient();
  const own = !!FILE_KINDS[kind]?.own;
  const send = useMutation({
    mutationFn: async () => sendFile(file!, { kind, firm, period, ...(companyId ? { company_id: companyId } : { group_id: await groupId(group) }) }),
    onSuccess: (saved) => {
      void store.invalidateQueries({ queryKey: ["imports"] });
      void store.invalidateQueries({ queryKey: ["groups"] });
      onSent({ ...saved, name: file!.name, private: own });
    },
  });
  const ready = file && kind && (!FILE_KINDS[kind].firm || firm.trim()) && (companyId || chosen(group));
  return (
    <form
      className="grid gap-5"
      onSubmit={(e) => {
        e.preventDefault();
        if (ready) send.mutate();
      }}
    >
      <Field label="File" hint="PDF, XLSX, CSV, HTML, JSON or TXT, up to 60 MB" required>
        {(p) => (
          <Input
            {...p}
            type="file"
            accept=".pdf,.xlsx,.csv,.html,.htm,.json,.txt"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="py-2 file:mr-3 file:rounded-full file:border file:border-muted file:bg-transparent file:px-3 file:text-ink"
          />
        )}
      </Field>
      <Field label="What is it?" required>
        {(p) => (
          <Select {...p} value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">Choose a kind</option>
            <optgroup label="Private to this company">
              {Object.entries(FILE_KINDS).filter(([, k]) => k.own).map(([id, k]) => (
                <option key={id} value={id} disabled={!companyId}>
                  {k.label}
                </option>
              ))}
            </optgroup>
            <optgroup label="For the peer group">
              {Object.entries(FILE_KINDS).filter(([, k]) => !k.own).map(([id, k]) => (
                <option key={id} value={id}>
                  {k.label}
                </option>
              ))}
            </optgroup>
          </Select>
        )}
      </Field>
      <p className="rounded-xl border px-4 py-3">
        {own
          ? "Private: only this company sees this file."
          : companyId
            ? `This file goes to the peer group${groupName ? ` “${groupName}”` : ""} of this company. Another company sees it only when you choose the same group for it.`
            : "This file goes to one peer group. Private files, such as company statements, are added after you choose a company."}
      </p>
      {!companyId && <GroupPick value={group} onChange={setGroup} />}
      <Field label="Firm the file is about" required={FILE_KINDS[kind]?.firm} hint={FILE_KINDS[kind]?.firm ? undefined : "Leave empty if it is about several firms"}>
        {(p) => <Input {...p} value={firm} onChange={(e) => setFirm(e.target.value)} />}
      </Field>
      <Field label="Year" hint="For example FY2025, if the file is about one year">
        {(p) => <Input {...p} value={period} onChange={(e) => setPeriod(e.target.value)} />}
      </Field>
      {send.error && <Trouble error={send.error} />}
      <Button look="main" type="submit" disabled={!ready || send.isPending} className="justify-self-start">
        {send.isPending ? "Sending" : "Send the file"}
      </Button>
    </form>
  );
}

/** Problems that the service found in a file, in its own words. */
export function Problems({ problems }: { problems: Record<string, unknown>[] }) {
  if (!problems.length) return null;
  return (
    <ul className="mt-2 grid gap-1 text-muted">
      {problems.slice(0, 8).map((p, i) => (
        <li key={i} className="[overflow-wrap:anywhere]">
          {p.subject ? `${String(p.subject)}: ` : ""}
          {String(p.message ?? p.code)}
        </li>
      ))}
      {problems.length > 8 && <li>and {problems.length - 8} more</li>}
    </ul>
  );
}
