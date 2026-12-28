import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, CircleArrowUp, CircleHelp, FileText, Highlighter, History as Clock, MessageSquarePlus, Settings as Gear } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router";
import { Toaster } from "sonner";
import { companies, runs } from "@/api/queries";
import { useSession } from "@/api/session";
import { transport } from "@/api/transport";
import { inApp, useNews } from "@/app/desk";
import { Button } from "@/components/ui/Button";
import { Field, Input } from "@/components/ui/Field";
import { Sheet, Tip } from "@/components/ui/Layer";
import { Empty, Loading, Trouble } from "@/components/ui/States";
import { ThemeSwitch } from "@/components/ui/ThemeSwitch";
import { useDraft } from "./chats";
import { ClearChats } from "./ClearChats";
import { CommandMenu } from "./CommandMenu";
import { LinkState } from "./LinkState";
import { day, RUN_STATUS } from "./words";

const item =
  "grid size-11 place-items-center rounded-full text-muted transition-colors duration-200 hover:bg-surface hover:text-ink aria-[current=page]:text-ink data-[state=open]:text-ink";
const icon = { size: 20, strokeWidth: 1.5, "aria-hidden": true } as const;
export type Panel = "history" | "settings" | "menu" | null;

export default function Shell() {
  const [panel, setPanel] = useState<Panel>(null);
  const reset = useDraft((s) => s.reset);
  const go = useNavigate();
  const waiting = useNews();
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPanel((p) => (p === "menu" ? null : "menu"));
      }
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);
  const fresh = () => {
    reset();
    void go("/console");
  };
  const sheet = (name: Panel) => ({ open: panel === name, onOpenChange: (open: boolean) => setPanel(open ? name : null) });
  return (
    <div className="flex h-full flex-col-reverse md:flex-row">
      <nav aria-label="Console" className="flex shrink-0 items-center justify-between gap-1 border-t px-3 py-2 md:w-[72px] md:flex-col md:justify-start md:border-t-0 md:border-r md:px-0 md:py-5">
        <Tip text="New chat">
          <button type="button" onClick={fresh} className={item} aria-label="New chat">
            <MessageSquarePlus {...icon} />
          </button>
        </Tip>
        <Tip text="History">
          <button type="button" onClick={() => setPanel("history")} className={item} aria-label="History">
            <Clock {...icon} />
          </button>
        </Tip>
        <Tip text="Files">
          <NavLink to="/console/files" className={item} aria-label="Files">
            <FileText {...icon} />
          </NavLink>
        </Tip>
        <Tip text="Reviews">
          <NavLink to="/console/reviews" className={item} aria-label="Reviews">
            <Highlighter {...icon} />
          </NavLink>
        </Tip>
        <Tip text="Settings">
          {inApp ? (
            <NavLink to="/console/settings" className={item} aria-label="Settings">
              <Gear {...icon} />
            </NavLink>
          ) : (
            <button type="button" onClick={() => setPanel("settings")} className={item} aria-label="Settings">
              <Gear {...icon} />
            </button>
          )}
        </Tip>
        {inApp && (
          <Tip text={waiting ? "An update is here" : "Updates"}>
            <NavLink to="/console/updates" className={`${item} relative`} aria-label={waiting ? "Updates, a new version is here" : "Updates"}>
              <CircleArrowUp {...icon} />
              {waiting && <span className="absolute top-2 right-2 size-2.5 rounded-full bg-red" aria-hidden />}
            </NavLink>
          </Tip>
        )}
        {inApp && (
          <Tip text="Help">
            <NavLink to="/console/help" className={item} aria-label="Help">
              <CircleHelp {...icon} />
            </NavLink>
          </Tip>
        )}
        <span className="hidden flex-1 md:block" />
        <ThemeSwitch />
        {transport().mode === "recorded" && (
          <Tip text="Back to the site">
            <NavLink to="/" className={item} aria-label="Back to the site">
              <ArrowLeft {...icon} />
            </NavLink>
          </Tip>
        )}
      </nav>
      <Outlet />
      <Sheet {...sheet("history")} side="left" title="History" about="Every run that the service keeps.">
        <RunList onOpen={() => setPanel(null)} />
      </Sheet>
      <Sheet {...sheet("settings")} side="left" title="Settings">
        <SettingsList />
      </Sheet>
      <CommandMenu {...sheet("menu")} onPanel={setPanel} onFresh={fresh} />
      <Toaster
        position="top-center"
        toastOptions={{ unstyled: true, classNames: { toast: "flex w-[356px] max-w-full gap-3 rounded-xl border border-muted bg-ground px-5 py-3.5 text-ink", actionButton: "ml-auto underline" } }}
      />
    </div>
  );
}

function RunList({ onOpen }: { onOpen: () => void }) {
  const list = useQuery(runs());
  const firms = useQuery(companies);
  if (list.error) return <Trouble error={list.error} onRetry={() => void list.refetch()} />;
  if (!list.data) return <Loading>Reading the runs</Loading>;
  if (!list.data.runs.length) return <Empty title="No runs yet">Start one from a new chat.</Empty>;
  const names = Object.fromEntries(firms.data?.companies.map((c) => [c.company_id, c.name]) ?? []);
  return (
    <>
      <ul>
        {list.data.runs.map((r) => (
          <li key={r.run_id} className="border-t">
            <NavLink to={`/console/run/${r.run_id}`} onClick={onOpen} className="block py-3 transition-colors duration-200 hover:text-muted aria-[current=page]:underline">
              <span className="block">{names[r.company_id] ?? "Unknown company"}</span>
              <span className="figures flex justify-between gap-3 text-muted">
                <span>{day(r.created_at)}</span>
                <span>
                  {RUN_STATUS[r.status] ?? r.status}
                  {r.pending_gate && ` at ${r.pending_gate}`}
                </span>
              </span>
            </NavLink>
          </li>
        ))}
      </ul>
      <p className="figures border-t pt-4 text-muted">
        {list.data.total > list.data.runs.length ? `The newest ${list.data.runs.length} of ${list.data.total} runs` : list.data.total === 1 ? "One run" : `${list.data.total} runs`}
      </p>
    </>
  );
}

function SettingsList() {
  const { token, setToken } = useSession();
  const [value, setValue] = useState(token);
  return (
    <div className="grid gap-8">
      <section className="flex items-center justify-between">
        <h3>Theme</h3>
        <ThemeSwitch />
      </section>
      <section className="grid gap-2 border-t pt-6">
        <h3>Connection</h3>
        <LinkState />
      </section>
      {transport().mode === "live" && (
      <section className="grid gap-3 border-t pt-6">
        <Field label="Access token" hint="Only needed when the service has one. Kept in memory, never stored.">
          {(p) => <Input {...p} type="password" autoComplete="off" value={value} onChange={(e) => setValue(e.target.value)} />}
        </Field>
        <Button className="justify-self-start" onClick={() => setToken(value.trim())} disabled={value.trim() === token}>
          Use this token
        </Button>
      </section>
      )}
      <section className="grid gap-3 border-t pt-6">
        <h3>Local chat history</h3>
        <ClearChats />
      </section>
    </div>
  );
}
