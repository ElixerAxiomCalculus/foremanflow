import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { api, ask, Fault, type Schemas } from "@/api/client";
import { Button } from "@/components/ui/Button";
import { Field, Input } from "@/components/ui/Field";
import { Loading, Trouble } from "@/components/ui/States";
import { day } from "@/console/words";

type Source = Schemas["SourceState"];
type Change = Schemas["SourceIn"];
export const PROMISE =
  "ForemanFlow is free and open source, so there is no company server paying for data. You use your own free accounts. Your keys stay on this computer. Paid plans of these services are optional and give more requests.";

interface About {
  why: string;
  without: string;
  page: string;
  link: string;
  steps: string[];
  paid?: { text: string; page: string };
}

/** The sign-up steps were read on the pages of each service on 28 December 2026. */
const ABOUT: Record<string, About> = {
  sec_edgar: {
    why: "Yearly figures of companies listed in the USA",
    without: "Without it, companies listed in the USA cannot be found as peers.",
    page: "https://www.sec.gov/os/accessing-edgar-data",
    link: "Read the rules of the SEC",
    steps: ["You need no account.", "The SEC asks automatic programs to say who they are.", "Your name and address go to the SEC only, with each request."],
  },
  openalex: {
    why: "Research papers about processes and materials",
    without: "Without it, the technology part has no research papers.",
    page: "https://openalex.org/settings/api-key",
    link: "Open OpenAlex",
    steps: ["Create a free account and confirm your email address.", "Open Settings, then API key.", "Copy the key and put it here."],
    paid: { text: "The free plan covers 1 dollar of use a day. More use costs money.", page: "https://help.openalex.org/access/pricing/" },
  },
  epo_ops: {
    why: "Patents of the European Patent Office and others",
    without: "Without it, everything about patents stays unknown.",
    page: "https://developers.epo.org/user/register",
    link: "Open the page of the EPO",
    steps: ["Register and choose the free access. The EPO may check your account first, and this can take a while.", "Log in, open My Apps and add an app.", "Copy the key and the secret of the app and put them here."],
    paid: { text: "The free plan covers 4 GB a week. More use costs money each year.", page: "https://www.epo.org/en/searching-for-patents/data/web-services/ops" },
  },
  comtrade: {
    why: "Imports and exports of whole countries",
    without: "Without it, the market part has no trade figures.",
    page: "https://comtrade.un.org/MyComtrade/APIPortal",
    link: "Open UN Comtrade",
    steps: ["Create a free account and log in.", "Open My API Portal and choose Generate API Key.", "Copy the key and put it here."],
  },
};
const LABELS: Record<string, string> = {
  sec_contact_name: "Contact name",
  sec_contact_email: "Contact email",
  openalex_api_key: "Key",
  epo_ops_key: "Key",
  epo_ops_secret: "Secret",
  comtrade_api_key: "Key",
};
const STATUS = { set: "Set", "not set": "Not set", waiting: "Waiting for approval" };

export const sources = { queryKey: ["sources"], queryFn: () => ask(api.GET("/settings/sources")) };
export const saveSource = (source: string, body: Change) => ask(api.POST("/settings/sources/{source}", { params: { path: { source } }, body }));

export function Keys({ level: Title = "h3" }: { level?: "h2" | "h3" }) {
  const list = useQuery(sources);
  if (list.error) return <Trouble error={list.error} onRetry={() => void list.refetch()} />;
  if (!list.data) return <Loading>Reading your sources</Loading>;
  return (
    <ul>
      {list.data.sources.map((s) => (
        <Card key={s.source} source={s} title={Title} />
      ))}
    </ul>
  );
}

const daysSince = (iso: string) => Math.floor((Date.now() - Date.parse(iso)) / 86_400_000);

function Card({ source: s, title: Title }: { source: Source; title: "h2" | "h3" }) {
  const about = ABOUT[s.source];
  const queries = useQueryClient();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [limit, setLimit] = useState("");
  const [busy, setBusy] = useState("");
  const [fault, setFault] = useState("");
  const [note, setNote] = useState("");
  const act = async (name: string, work: () => Promise<Source>, done: string) => {
    setBusy(name);
    setFault("");
    setNote("");
    try {
      const now = await work();
      queries.setQueryData<Schemas["SourceList"]>(["sources"], (old) => old && { sources: old.sources.map((o) => (o.source === s.source ? now : o)) });
      setValues({});
      setLimit("");
      setNote(done);
    } catch (e) {
      setFault(e instanceof Fault ? [e.message, ...e.problems.map((p) => p.problem)].join(". ") : "It could not be saved");
    }
    setBusy("");
  };
  const change = (name: string, body: Change, done: string) => act(name, () => saveSource(s.source, body), done);
  const full = s.fields.every((f) => values[f]?.trim());
  const waits = s.waiting_since ? daysSince(s.waiting_since) : 0;
  const id = `source-${s.source}`;
  return (
    <li className="border-t py-3.5">
      <div className="flex items-center gap-4">
        <div className="mr-auto">
          <Title className="text-lg">{s.name}</Title>
          <p className="text-muted">{about.why}</p>
        </div>
        <span className={s.status === "set" ? "" : "text-muted"}>{STATUS[s.status]}</span>
        <Button aria-expanded={open} aria-controls={id} aria-label={`${open ? "Close" : s.status === "set" ? "Change" : "Set up"} ${s.name}`} onClick={() => setOpen(!open)}>
          {open ? "Close" : s.status === "set" ? "Change" : "Set up"}
        </Button>
      </div>
      {s.status === "waiting" && waits >= 3 && <p className="mt-2">You asked for this account {waits} days ago. An answer may be in your mailbox by now.</p>}
      {open && (
        <div id={id} className="mt-4 grid gap-5 rounded-card border bg-surface p-5">
          <ol className="grid list-decimal gap-1 pl-5">
            {about.steps.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ol>
          <a href={about.page} className="flex items-center gap-2 justify-self-start underline">
            {about.link}
            <ExternalLink size={16} strokeWidth={1.5} aria-hidden />
          </a>
          <form
            className="grid gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              void change("save", { action: "save", values }, "Saved. Now test it.");
            }}
          >
            <div className="grid gap-4 sm:grid-cols-2">
              {s.fields.map((f) => (
                <Field key={f} label={LABELS[f] ?? f}>
                  {(p) => (
                    <Input
                      {...p}
                      type={f.startsWith("sec_") ? (f.endsWith("email") ? "email" : "text") : "password"}
                      autoComplete="off"
                      spellCheck={false}
                      placeholder={s.status === "set" ? "Saved. Type to replace it" : ""}
                      value={values[f] ?? ""}
                      onChange={(e) => setValues({ ...values, [f]: e.target.value })}
                    />
                  )}
                </Field>
              ))}
            </div>
            <div className="flex flex-wrap gap-3">
              <Button type="submit" look="main" disabled={!full || !!busy}>
                Save
              </Button>
              <Button
                disabled={s.status !== "set" || !!busy}
                onClick={() => void act("test", () => ask(api.POST("/settings/sources/{source}/test", { params: { path: { source: s.source } } })), "")}
              >
                {busy === "test" ? "Asking the service" : "Test"}
              </Button>
              {s.status === "set" && (
                <Button look="plain" disabled={!!busy} onClick={() => void change("remove", { action: "remove", values: {} }, "Removed from this computer.")}>
                  Remove
                </Button>
              )}
              {s.source === "epo_ops" && s.status === "not set" && (
                <Button look="plain" disabled={!!busy} onClick={() => void change("wait", { action: "wait", values: {} }, "ForemanFlow works without it. It reminds you after a few days.")}>
                  I wait for approval
                </Button>
              )}
            </div>
          </form>
          <p role="status" className="empty:hidden">
            {note || (s.last_test && `${s.last_test.message} Tested on ${day(s.last_test.at)}.`)}
          </p>
          {fault && <p role="alert">{fault}</p>}
          {s.limit && about.paid && (
            <form
              className="grid gap-3 border-t pt-5"
              onSubmit={(e) => {
                e.preventDefault();
                const amount = Number(limit);
                void change("limit", { action: "save", values: {}, limit: amount > s.limit!.free ? amount : null }, "The new limit is used at once.");
              }}
            >
              <p>
                ForemanFlow stops at {s.limit.amount} {s.limit.unit} a {s.limit.period}. {about.paid.text} Raise the limit only if you have a paid plan. <a href={about.paid.page} className="underline">See the plans</a>
              </p>
              <div className="flex flex-wrap items-end gap-3">
                <Field label={`Your limit in ${s.limit.unit} a ${s.limit.period}`}>
                  {(p) => <Input {...p} type="number" min={s.limit!.free} max={1000} step="any" value={limit} placeholder={String(s.limit!.amount)} onChange={(e) => setLimit(e.target.value)} />}
                </Field>
                <Button type="submit" disabled={!limit || !!busy}>
                  Save the limit
                </Button>
              </div>
            </form>
          )}
          <p className="text-muted">{about.without}</p>
        </div>
      )}
    </li>
  );
}
