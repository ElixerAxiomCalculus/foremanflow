import { useEffect, useState } from "react";
import known from "@/content/releases.json";
import { Button } from "@/components/ui/Button";
import { Toggle } from "@/components/ui/Field";
import { day } from "@/console/words";
import { type About, call, type Prefs, type Release, useDesk } from "./desk";

const mb = (bytes: number) => `${(bytes / 1e6).toFixed(0)} MB`;
const numbers = (version: string) => version.split(/[.-]/).slice(0, 3).map(Number);
/** Whether a version came later than another one. */
export function later(a: string, b: string) {
  const [x, y] = [numbers(a), numbers(b)];
  const i = x.findIndex((n, k) => n !== y[k]);
  return i >= 0 && x[i] > y[i];
}

export default function Updates() {
  const { news, prefs, about, save } = useDesk();
  const [fault, setFault] = useState("");
  const [asked, setAsked] = useState(false);
  const act = (command: string, args?: Record<string, unknown>) => {
    setFault("");
    return call(command, args).catch((e: unknown) => setFault(String(e)));
  };
  useEffect(() => {
    if (about && prefs && prefs.seen_version !== about.version) void save({ seen_version: about.version });
  }, [about, prefs, save]);
  if (!prefs || !about) return null;
  const waiting = ["available", "loading", "ready"].includes(news.state);
  const fresh = (news.releases ?? []).filter((r) => later(r.version, about.version));
  return (
    <main className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto max-w-[760px] px-5 py-10 md:px-10">
        <h1 className="mb-8 text-3xl">Updates</h1>
        {about.old && <OldVersion about={about} />}
        <section className="grid gap-4 border-t py-8" aria-live="polite">
          <h2 className="figures text-xl">{waiting ? `Version ${news.version} is here` : `This is version ${about.version}`}</h2>
          {news.state === "loading" && (
            <p className="figures text-muted">
              Fetching {mb(news.done)} of {mb(news.size)}
            </p>
          )}
          {news.state === "available" && <p className="figures text-muted">{news.size ? `${mb(news.size)} to fetch. ` : ""}Python and the models are only fetched again when they changed.</p>}
          {news.state === "ready" && <p className="text-muted">It is fetched, and its signature fits. ForemanFlow closes for a moment and opens again. Your companies, runs and keys stay.</p>}
          {waiting && (
            <div className="flex flex-wrap gap-3">
              {news.state === "available" ? (
                <Button look="main" onClick={() => void act("update_download")}>
                  Fetch it
                </Button>
              ) : (
                <>
                  <Button look="main" disabled={news.state !== "ready"} onClick={() => void act("update_install")}>
                    Update now
                  </Button>
                  <Button disabled={news.state !== "ready"} aria-pressed={news.at_close} onClick={() => void act("update_at_close", { on: !news.at_close })}>
                    {news.at_close ? "It updates when you close ForemanFlow" : "Tonight when I close ForemanFlow"}
                  </Button>
                </>
              )}
              <Button look="plain" onClick={() => void act("update_skip").then((p) => p && useDesk.setState({ prefs: p as Prefs }))}>
                Skip this version
              </Button>
            </div>
          )}
          {!waiting && (
            <div className="flex flex-wrap items-center gap-4">
              <Button disabled={news.state === "checking"} onClick={() => void act("update_check").then(() => setAsked(true))}>
                {news.state === "checking" ? "Looking" : "Look for an update"}
              </Button>
              <p className="text-muted">
                {asked && news.state === "none" && !news.note ? "This is the newest version." : news.checked ? `Last looked on ${day(new Date(news.checked * 1000).toISOString())}` : ""}
              </p>
            </div>
          )}
          {(fault || news.note) && <p role="alert">{fault || news.note}</p>}
        </section>
        {fresh.length > 0 && <Changes title="What it brings" list={fresh} />}
        <section className="grid gap-2 border-t py-8">
          <Toggle label="Fetch updates by itself" checked={prefs.auto_download} onCheckedChange={(auto_download) => void save({ auto_download })} />
          <Toggle label="Take part in the beta" checked={prefs.beta} onCheckedChange={(beta) => void save({ beta })} />
          <p className="text-muted">Once a day ForemanFlow asks GitHub for the newest version. It never updates during a run. Beta versions come earlier and are tested less.</p>
        </section>
        <Changes title={`What's new in ${about.version}`} list={(known as Release[]).filter((r) => r.version === about.version)} />
      </div>
    </main>
  );
}

function Changes({ title, list }: { title: string; list: Release[] }) {
  if (!list.length) return null;
  return (
    <section className="grid gap-5 border-t py-8">
      <h2 className="figures text-xl">{title}</h2>
      {list.map((r) => (
        <div key={r.version} className="grid gap-4">
          {list.length > 1 && <h3 className="figures">Version {r.version}</h3>}
          <p>{r.summary}</p>
          {(["added", "changed", "fixed"] as const).map(
            (kind) =>
              r[kind].length > 0 && (
                <div key={kind}>
                  <p className="text-muted capitalize">{kind}</p>
                  <ul className="mt-1 grid list-disc gap-1 pl-5">
                    {r[kind].map((text) => (
                      <li key={text}>{text}</li>
                    ))}
                  </ul>
                </div>
              ),
          )}
        </div>
      ))}
    </section>
  );
}

/** Shown while the service of the version before does the work. */
export function OldVersion({ about }: { about: About }) {
  return (
    <div role="alert" className="mb-8 grid gap-3 rounded-card border bg-surface p-5">
      <p className="figures">
        Version {about.version} did not start here, so ForemanFlow works with version {about.old} again. Your companies, runs and keys are as they were before the update.
      </p>
      <Button className="justify-self-start" onClick={() => void call("back_leave")}>
        Try version {about.version} again
      </Button>
    </div>
  );
}
