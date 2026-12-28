import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";
import { useSession } from "@/api/session";
import { Bearing } from "@/components/bearing/Bearing";
import { Button } from "@/components/ui/Button";
import { Ask } from "@/components/ui/Layer";
import { FirstStart } from "@/setup/FirstStart";
import { Parts } from "@/setup/Parts";
import { toast } from "sonner";
import { type About, call, hear, type News, type Prefs, type Progress, type Service, useDesk } from "./desk";
import { Notices } from "./Notices";

type Stop = Exclude<Extract<Service, { state: "stopped" }>["reason"], "runtime">;
const STOPS: Record<Stop, { title: string; text: string }> = {
  start: { title: "It could not start", text: "Windows did not let the calculation service start. A virus scanner may have stopped it. Your data is safe." },
  slow: { title: "It takes too long", text: "The calculation service did not answer within three minutes. The computer may be short of memory. Close other programs and try again." },
  ended: { title: "It stopped again", text: "The calculation service ended three times within ten minutes. The computer may be short of memory. Runs that were moving go on after the next start." },
  newer_database: { title: "Your data is newer", text: "It was saved by a later version of ForemanFlow. This version leaves it untouched. Install the latest version to go on." },
  migration: { title: "The update did not fit", text: "Your data could not be brought to the new version. It was put back exactly as it was before the update." },
  damaged_database: { title: "Your data is damaged", text: "The file with your companies and runs cannot be read. You can go back to the last backup. The damaged file is kept beside it." },
};

/** Shows the console once the service answers, and says what happened when it does not. */
export function Start({ children }: { children: ReactNode }) {
  const { service, prefs, setup, about } = useDesk();
  const queries = useQueryClient();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const read = async () => {
      const found = await call<Service>("service");
      if (found.state === "ready") {
        useSession.getState().connect(found.address, found.token);
        setOpen(true);
        void queries.invalidateQueries();
      } else if (found.state === "stopped") setOpen(false);
      useDesk.setState({ service: found });
    };
    const stop = hear("service", () => void read());
    const look = () => void call<Progress>("setup_state").then((found) => useDesk.setState({ setup: found }));
    const end = hear("setup", look);
    const news = () => void call<News>("update_state").then((found) => useDesk.setState({ news: found }));
    const quiet = hear("update", news);
    look();
    news();
    void call<About>("about").then((found) => useDesk.setState({ about: found }));
    void read();
    void call<Prefs>("prefs").then((found) => useDesk.setState({ prefs: found }));
    return () => {
      stop();
      end();
      quiet();
    };
  }, [queries]);
  // The shell saves the new size when its downloads are done.
  useEffect(() => {
    if (setup.finished) void call<Prefs>("prefs").then((found) => useDesk.setState({ prefs: found }));
  }, [setup.finished]);

  const updated = open && !!prefs?.seen_version && !!about && !about.old && prefs.seen_version !== about.version;
  useEffect(() => {
    if (updated) toast(`ForemanFlow is now version ${about!.version}.`, { id: "updated", duration: 12_000, action: { label: "What's new", onClick: () => location.assign("/console/updates") } });
  }, [updated, about]);

  if (!prefs) return null;
  if (!prefs.setup_done && !(service.state === "stopped" && service.reason !== "runtime")) return <FirstStart prefs={prefs} />;
  const missing = service.state === "stopped" && service.reason === "runtime";
  if (missing || (service.state === "off" && setup.parts.length > 0))
    return (
      <Screen title={missing && !setup.parts.length ? "A part is missing" : "Fetching the parts"}>
        <p className="max-w-[60ch] text-lg">The calculation service waits for its programs. Your data is safe.</p>
        <div className="grid w-full max-w-[640px] gap-5 text-left">
          <Parts size={prefs.size} />
        </div>
        {about?.can_go_back && !setup.running && (
          <Button look="plain" onClick={() => void call("back_use")}>
            Go on with version {about.can_go_back}
          </Button>
        )}
      </Screen>
    );
  if (service.state === "stopped" && service.reason !== "runtime") return <Stopped reason={service.reason} detail={service.detail} />;
  if (!open)
    return (
      <Screen title="Starting">
        <p role="status" className="text-muted">
          The calculation service wakes up. This takes a few seconds.
        </p>
      </Screen>
    );
  return (
    <>
      {children}
      {about?.old && !location.pathname.endsWith("/updates") && <Old about={about} />}
      {service.state === "starting" && (
        <p role="alert" className="fixed inset-x-0 bottom-0 z-50 border-t bg-surface px-6 py-3 text-center">
          The calculation service stopped and starts again. Your runs go on by themselves.
        </p>
      )}
      <Notices />
      <Closing />
    </>
  );
}

function Screen({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="grid h-dvh content-center justify-items-center gap-5 px-8 text-center">
      <Bearing className="aspect-square w-56" speed={0.5} fps={24} />
      <h1 className="title mt-4 text-[84px]">{title}</h1>
      {children}
    </main>
  );
}

function Stopped({ reason, detail }: { reason: Stop; detail: string }) {
  const about = useDesk((s) => s.about);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const { title, text } = STOPS[reason];
  const restore = async () => {
    setBusy(true);
    await call<string>("service_restore").catch((e: unknown) => setNote(String(e)));
    setBusy(false);
  };
  return (
    <Screen title={title}>
      <p role="alert" className="max-w-[60ch] text-lg">
        {text}
      </p>
      {(note || detail) && <p className="text-muted">{note || detail}</p>}
      <div className="flex gap-3">
        {reason === "damaged_database" && (
          <Button look="main" disabled={busy} onClick={() => void restore()}>
            Go back to the last backup
          </Button>
        )}
        {about?.can_go_back && (
          <Button disabled={busy} onClick={() => void call("back_use")}>
            Go back to version {about.can_go_back}
          </Button>
        )}
        <Button look={reason === "damaged_database" ? "line" : "main"} disabled={busy} onClick={() => void call("service_restart")}>
          Try again
        </Button>
      </div>
    </Screen>
  );
}

/** One line on every page while an older version does the work; the page Updates says more. */
function Old({ about }: { about: About }) {
  const [shown, setShown] = useState(true);
  if (!shown) return null;
  return (
    <div role="status" className="figures fixed inset-x-0 bottom-0 z-40 md:left-[72px] flex items-center justify-center gap-4 border-t bg-surface px-6 py-2">
      <span>
        Version {about.version} did not start here. ForemanFlow works with version {about.old} again.
      </span>
      <Button look="plain" fit="tight" onClick={() => setShown(false)}>
        Close
      </Button>
    </div>
  );
}

/** Asks what to do with a run that is still moving. */
function Closing() {
  const [open, setOpen] = useState(false);
  useEffect(
    () =>
      hear("closing", () => {
        setOpen(true);
        void call("leave", { choice: "asked" });
      }),
    [],
  );
  return (
    <Ask
      open={open}
      onOpenChange={setOpen}
      title="A run is still moving"
      about="It can go on in the background, with a sign beside the Windows clock. Or it stops now and continues at the next start."
      yes="Keep it running"
      onYes={() => void call("leave", { choice: "tray" })}
      also={{ text: "Stop for now", then: () => void call("leave", { choice: "stop" }) }}
    />
  );
}
