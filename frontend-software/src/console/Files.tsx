import { useQuery } from "@tanstack/react-query";
import { CircleAlert, Lock, Users } from "lucide-react";
import { useState } from "react";
import { companies, imports, peerGroups } from "@/api/queries";
import { Button } from "@/components/ui/Button";
import { Field, Select } from "@/components/ui/Field";
import { Sheet } from "@/components/ui/Layer";
import { Empty, Loading, Trouble } from "@/components/ui/States";
import { FileNote } from "./Bubble";
import { FileForm, Problems, type Sent } from "./files/FileForm";
import { FILE_STATUS, kindLabel } from "./files/kinds";
import { day } from "./words";

export default function Files() {
  const [companyId, setCompanyId] = useState("");
  const [add, setAdd] = useState(false);
  const [sent, setSent] = useState<Sent | null>(null);
  const list = useQuery(imports(companyId || undefined));
  const firms = useQuery(companies);
  const groups = useQuery(peerGroups);
  const groupOf = (id: string | null) => groups.data?.groups.find((g) => g.group_id === id)?.name ?? "a peer group";
  return (
    <main className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto max-w-[1040px] px-5 py-10 md:px-10">
        <div className="flex flex-wrap items-end justify-between gap-5">
          <h1 className="text-3xl">Files</h1>
          <Button look="main" onClick={() => setAdd(true)}>
            Add a file
          </Button>
        </div>
        <div className="mt-8 max-w-md">
          <Field label="Show the files of" hint={companyId ? "Its private files and those of its peer group" : "The files of every peer group. Private files appear when you choose a company"}>
            {(p) => (
              <Select {...p} value={companyId} onChange={(e) => setCompanyId(e.target.value)}>
                <option value="">All peer groups</option>
                {firms.data?.companies.map((c) => (
                  <option key={c.company_id} value={c.company_id}>
                    {c.name}
                    {c.synthetic ? " (synthetic)" : ""}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <div className="mt-8" aria-live="polite">
          {sent && (
            <div className="mb-6">
              <FileNote file={{ ...sent, kind: "file", type: sent.kind }} />
            </div>
          )}
          {list.error ? (
            <Trouble error={list.error} onRetry={() => void list.refetch()} />
          ) : !list.data ? (
            <Loading>Reading the files</Loading>
          ) : !list.data.imports.length ? (
            <Empty title="No files yet">
              <p>A panel with figures of other firms helps most. Reports and datasheets fill the technology part.</p>
            </Empty>
          ) : (
            <>
              <ul>
                {list.data.imports.map((f) => (
                  <li key={f.document_id} className="grid gap-x-6 gap-y-1 border-t py-4 sm:grid-cols-[1.2fr_1fr_auto]">
                    <div>
                      <p>{kindLabel(f.kind)}</p>
                      <p className="text-muted">{f.firm ?? "No firm given"}</p>
                    </div>
                    <div className="figures">
                      <p className="flex items-center gap-2">
                        {(f.status === "failed" || f.status === "partial") && <CircleAlert size={16} className="shrink-0 text-red" aria-hidden />}
                        {FILE_STATUS[f.status] ?? f.status}
                      </p>
                      <p className="text-muted">{f.records > 0 ? `${f.records} records` : ""}</p>
                      <Problems problems={f.problems} />
                    </div>
                    <div className="text-muted sm:text-right">
                      <p className="flex items-center gap-2 sm:justify-end">
                        {f.private ? <Lock size={15} aria-hidden /> : <Users size={15} aria-hidden />}
                        {f.private ? "Private" : groupOf(f.group_id)}
                        {f.synthetic && ", synthetic"}
                      </p>
                      <p>{day(f.saved_at)}</p>
                    </div>
                  </li>
                ))}
              </ul>
              <p className="figures border-t pt-4 text-muted">
                {list.data.imports.length} of {list.data.total} files. Problems found later, during a run, are not listed here.
              </p>
            </>
          )}
        </div>
      </div>
      <Sheet open={add} onOpenChange={setAdd} title="Add a file">
        <FileForm
          companyId={companyId || undefined}
          onSent={(f) => {
            setSent(f);
            setAdd(false);
          }}
        />
      </Sheet>
    </main>
  );
}
