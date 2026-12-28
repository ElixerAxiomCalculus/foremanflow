import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";
import { api, ask } from "@/api/client";
import { companies } from "@/api/queries";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select, Toggle } from "@/components/ui/Field";
import { Ask } from "@/components/ui/Layer";
import { Loading } from "@/components/ui/States";
import { ThemeSwitch } from "@/components/ui/ThemeSwitch";
import { ClearChats } from "@/console/ClearChats";
import { clearChats, useDraft } from "@/console/chats";
import { Keys, PROMISE } from "@/setup/Keys";
import { Parts } from "@/setup/Parts";
import { SizeChoice, sizeOf } from "@/setup/Sizes";
import { type Computer, call, type Size, useDesk } from "./desk";

interface DataInfo {
  folder: string;
  user_bytes: number;
  heavy_folder: string;
  heavy_bytes: number;
  last_backup: string | null;
}
const size = (bytes: number) => (bytes < 1e9 ? `${(bytes / 1e6).toFixed(0)} MB` : `${(bytes / 1e9).toFixed(1)} GB`);

const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <section className="grid gap-5 border-t py-8" aria-label={title}>
    <h2 className="text-xl">{title}</h2>
    {children}
  </section>
);

export default function Settings() {
  const { prefs, save } = useDesk();
  if (!prefs) return null;
  return (
    <main className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto max-w-[760px] px-5 py-10 md:px-10">
        <h1 className="mb-8 text-3xl">Settings</h1>
        <Section title="You">
          <div className="grid gap-5 sm:grid-cols-2">
            <Kept label="Your name" name="name" />
            <Kept label="Company" name="company" />
          </div>
          <Toggle label="Tell me through Windows when a decision is needed or a run ends" checked={prefs.notify} onCheckedChange={(notify) => void save({ notify })} />
          <div className="flex items-center justify-between">
            Theme
            <ThemeSwitch />
          </div>
        </Section>
        <Section title="Data sources">
          <p>{PROMISE}</p>
          <Keys />
        </Section>
        <Installation />
        <YourData />
        <Section title="Local chat history">
          <ClearChats />
        </Section>
      </div>
    </main>
  );
}

function Kept({ label, name }: { label: string; name: "name" | "company" }) {
  const { prefs, save } = useDesk();
  const [value, setValue] = useState(prefs?.[name] ?? "");
  return <Field label={label}>{(p) => <Input {...p} maxLength={120} value={value} onChange={(e) => setValue(e.target.value)} onBlur={() => void save({ [name]: value.trim() })} />}</Field>;
}

function Installation() {
  const { prefs, setup } = useDesk();
  const [pc, setPc] = useState<Computer | null>(null);
  const [value, setValue] = useState<Size>(prefs!.size);
  const [repair, setRepair] = useState(false);
  const [fault, setFault] = useState("");
  useEffect(() => void call<Computer>("computer").then(setPc).catch(() => undefined), []);
  const start = (to: Size, again: boolean) => {
    setFault("");
    void call("setup_start", { size: to, repair: again }).catch((e: unknown) => setFault(String(e)));
  };
  return (
    <Section title="Size of the installation">
      <p>Now installed: {sizeOf(prefs!.size).name}. A smaller size stops using the larger parts, but the models stay on the disk.</p>
      {setup.parts.length > 0 && !setup.finished ? (
        <Parts size={value} />
      ) : (
        <>
          {pc && <SizeChoice value={value} onChange={setValue} pc={pc} />}
          <div className="flex flex-wrap gap-3">
            <Button look="main" disabled={value === prefs!.size} onClick={() => start(value, false)}>
              Change the size
            </Button>
            <Button onClick={() => setRepair(true)}>Repair</Button>
          </div>
        </>
      )}
      {fault && <p role="alert">{fault}</p>}
      <Ask
        open={repair}
        onOpenChange={setRepair}
        title="Repair the installation?"
        about="The packages are put in place again, and every model file is compared with its checksum. Damaged files are fetched again. Your companies, runs and keys are not touched."
        yes="Repair it"
        onYes={() => start(prefs!.size, true)}
      />
    </Section>
  );
}

function YourData() {
  const firms = useQuery(companies);
  const queries = useQueryClient();
  const [info, setInfo] = useState<DataInfo | null>(null);
  const [id, setId] = useState("");
  const [asking, setAsking] = useState<"one" | "all" | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const look = () => call<DataInfo>("data_info").then(setInfo).catch(() => undefined);
  useEffect(() => void look(), []);
  const act = async (work: () => Promise<string>) => {
    setBusy(true);
    setNote("");
    setNote(await work().catch((e: unknown) => (e instanceof Error ? e.message : String(e))));
    setBusy(false);
    void look();
  };
  const firm = firms.data?.companies.find((c) => c.company_id === id);
  const removeOne = async () => {
    await ask(api.POST("/companies/{company_id}/removal", { params: { path: { company_id: id } } }));
    if (useDraft.getState().companyId === id) useDraft.getState().reset();
    // Local chats hold words about the company, too.
    await clearChats();
    setId("");
    await queries.invalidateQueries();
    return "The company is deleted, with its runs, its private files and the local chat history.";
  };
  return (
    <Section title="Your data">
      {info ? (
        <dl className="figures grid grid-cols-[auto_1fr_auto] gap-x-6 gap-y-2">
          <dt className="text-muted">Your companies, runs and keys</dt>
          <dd className="break-all">{info.folder}</dd>
          <dd>{size(info.user_bytes)}</dd>
          <dt className="text-muted">Python and models</dt>
          <dd className="break-all">{info.heavy_folder}</dd>
          <dd>{size(info.heavy_bytes)}</dd>
        </dl>
      ) : (
        <Loading>Measuring the folders</Loading>
      )}
      <p>
        This data is not encrypted. Anyone who can use your Windows account can read it. We suggest BitLocker or device encryption, which protects the whole drive. <a href="https://learn.microsoft.com/windows/security/operating-system-security/data-protection/bitlocker/" className="underline">Read about BitLocker</a>
      </p>
      <div className="flex flex-wrap gap-3">
        <Button onClick={() => void call("data_open")}>Open the folder</Button>
        <Button disabled={busy} onClick={() => void act(async () => ((await call<string | null>("data_export")) ? "Everything is saved in the file. Your keys are not in it." : ""))}>
          Export everything
        </Button>
      </div>
      <div className="flex flex-wrap items-end gap-3 border-t pt-5">
        <Field label="Delete one company">
          {(p) => (
            <Select {...p} value={id} onChange={(e) => setId(e.target.value)}>
              <option value="">Choose a company</option>
              {firms.data?.companies.map((c) => (
                <option key={c.company_id} value={c.company_id}>
                  {c.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Button disabled={!id || busy} onClick={() => setAsking("one")}>
          Delete it
        </Button>
      </div>
      <Button className="justify-self-start" disabled={busy} onClick={() => setAsking("all")}>
        Delete everything
      </Button>
      <p role="status" className="empty:hidden">
        {note}
      </p>
      <Ask
        open={asking === "one"}
        onOpenChange={(o) => !o && setAsking(null)}
        title={`Delete ${firm?.name ?? "this company"}?`}
        about="Its figures, runs, reports and private files go for good, and so do the backups that hold them. The local chat history is cleared too."
        yes="Delete it"
        onYes={() => void act(removeOne)}
      />
      <Ask
        open={asking === "all"}
        onOpenChange={(o) => !o && setAsking(null)}
        title="Delete everything?"
        about="All companies, runs, files, keys and settings go for good. ForemanFlow restarts and begins with the guide. Python and the models stay, because they hold nothing of yours."
        yes="Delete everything"
        onYes={() => void act(() => call("data_delete").then(() => ""))}
      />
    </Section>
  );
}
