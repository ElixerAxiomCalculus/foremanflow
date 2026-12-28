import { useEffect, useState } from "react";
import { type Computer, call, type Prefs, type Size, useDesk } from "@/app/desk";
import { Button } from "@/components/ui/Button";
import { Field, Input } from "@/components/ui/Field";
import { Loading } from "@/components/ui/States";
import { Guide } from "./Guide";
import { Keys, PROMISE, saveSource } from "./Keys";
import { Parts, reached } from "./Parts";
import { Checks, SizeChoice } from "./Sizes";

const NAMES = ["Welcome", "How it works", "About you", "This computer", "Download", "Data keys", "Ready"];
const TITLES = ["Hello", "How it works", "About you", "This computer", "Fetching the parts", "Your data keys", "All set"];
const LAST = NAMES.length;
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/** The first start. Each step is saved, so it goes on where it was left. */
export function FirstStart({ prefs }: { prefs: Prefs }) {
  const { save, setup, service } = useDesk();
  const step = Math.min(Math.max(prefs.setup_step, 1), LAST);
  const [me, setMe] = useState({ name: prefs.name, company: prefs.company, contact_name: prefs.contact_name, contact_email: prefs.contact_email });
  const [size, setSize] = useState<Size | null>(null);
  const [fault, setFault] = useState("");
  const [busy, setBusy] = useState(false);
  const chosen = size ?? prefs.size;
  const got = reached(setup.parts);
  const go = (to: number, more: Partial<Prefs> = {}) => save({ ...more, setup_step: to });

  // After a restart in the middle the download goes on by itself.
  const idle = step === 5 && !setup.running && !setup.parts.length;
  useEffect(() => {
    if (idle) void call("setup_start", { size: prefs.size, repair: false }).catch((e: unknown) => setFault(String(e)));
  }, [idle, prefs.size]);

  const contact = !!me.contact_name.trim() || !!me.contact_email.trim();
  const wrong = contact && !(me.contact_name.trim() && EMAIL.test(me.contact_email.trim()));
  // The address waits here until the service can put it into the key file.
  const ready = service.state === "ready";
  useEffect(() => {
    if (step < 6 || !ready || !prefs.contact_email) return;
    void saveSource("sec_edgar", { action: "save", values: { sec_contact_name: prefs.contact_name, sec_contact_email: prefs.contact_email } })
      .then(() => save({ contact_name: "", contact_email: "" }))
      .catch(() => undefined);
  }, [step, ready, prefs.contact_email, prefs.contact_name, save]);

  const finish = async (example: boolean) => {
    useDesk.setState({ example });
    await save({ setup_done: true, seen_version: useDesk.getState().about?.version ?? "" });
  };
  const next = async () => {
    if (step === LAST) return finish(true);
    if (step === 3) {
      const trimmed = Object.fromEntries(Object.entries(me).map(([k, v]) => [k, v.trim()]));
      return go(4, trimmed);
    }
    if (step === 4) {
      await go(5, { size: chosen });
      // Another size than before; the same one starts by itself.
      if (setup.parts.length && setup.size !== chosen) {
        await call("setup_pause");
        await call("setup_start", { size: chosen, repair: false });
      }
      return;
    }
    if (step === 5) {
      // What is here already can be used; the rest is offered again in the settings.
      if (!setup.finished) await call("setup_pause");
      await go(6, { size: got! });
      if (service.state !== "ready" && service.state !== "starting") await call("service_restart");
      return;
    }
    return go(step + 1);
  };
  const act = async () => {
    setBusy(true);
    setFault("");
    await next().catch((e: unknown) => setFault(String(e)));
    setBusy(false);
  };

  const partial = step === 5 && got && !setup.finished;
  const blocked = busy || (step === 3 && wrong) || (step === 5 && !got);
  return (
    <Guide
      step={step}
      names={NAMES}
      title={TITLES[step - 1]}
      next={step === LAST ? "Run the example" : step === 1 ? "Begin" : step === 4 ? "Fetch the parts" : partial ? (got === "basic" ? "Go on with Basic" : "Go on without Qwen") : "Go on"}
      onNext={() => void act()}
      busy={blocked}
      onBack={step > 1 ? () => void go(step - 1) : undefined}
      aside={step === 5 && !got ? "The first part is needed to go on." : undefined}
    >
      {step === 1 && (
        <>
          <p className="text-xl">ForemanFlow compares the costs of your manufacturing company with the best observed peers. It shows where you stand and what each gap is worth. Every figure opens its source.</p>
          <p className="border-l-2 border-ink pl-4 text-muted">It makes no forecasts and gives no advice. It has not been checked against real companies yet.</p>
        </>
      )}
      {step === 2 && (
        <dl className="grid gap-5 text-lg">
          {[
            ["Where it runs", "On this computer. There is no account."],
            ["What you decide", "The scope, the peers and the final report. Nothing goes on without your yes."],
            ["What is sent outside", "Names of peer firms, product codes and trade codes. Never your figures."],
          ].map(([a, b]) => (
            <div key={a} className="border-t pt-4">
              <dt className="text-muted">{a}</dt>
              <dd>{b}</dd>
            </div>
          ))}
        </dl>
      )}
      {step === 3 && (
        <>
          <Field label="Your name" hint="Only shown in this app. You can leave it empty.">
            {(p) => <Input {...p} maxLength={80} value={me.name} onChange={(e) => setMe({ ...me, name: e.target.value })} />}
          </Field>
          <Field label="Company" hint="You can leave it empty.">
            {(p) => <Input {...p} maxLength={120} value={me.company} onChange={(e) => setMe({ ...me, company: e.target.value })} />}
          </Field>
          <div className="grid gap-5 border-t pt-5">
            <p>The SEC in the USA asks automatic programs to say who they are. This name and address go to the SEC only. Leave both empty if you do not need figures of companies listed in the USA.</p>
            <div className="grid gap-5 sm:grid-cols-2">
              <Field label="Contact name" error={wrong && !me.contact_name.trim() ? "The SEC needs both" : undefined}>
                {(p) => <Input {...p} maxLength={80} value={me.contact_name} onChange={(e) => setMe({ ...me, contact_name: e.target.value })} />}
              </Field>
              <Field label="Contact email" error={wrong && me.contact_name.trim() && !EMAIL.test(me.contact_email.trim()) ? "This is not an email address" : undefined}>
                {(p) => <Input {...p} type="email" maxLength={120} value={me.contact_email} onChange={(e) => setMe({ ...me, contact_email: e.target.value })} />}
              </Field>
            </div>
          </div>
        </>
      )}
      {step === 4 && <ComputerStep size={size} onSize={setSize} />}
      {step === 5 && <Parts size={prefs.size} />}
      {step === 6 && (
        <>
          <p>{PROMISE}</p>
          {ready ? <Keys level="h2" /> : <Loading>The calculation service starts for the first time. This can take a minute.</Loading>}
          <p className="text-muted">Every key is optional, and you can add it later in the settings. Without one, its part of the report stays empty and says so.</p>
        </>
      )}
      {step === LAST && (
        <>
          <p className="text-xl">The bearing is complete, and so is the setup.</p>
          <p>Start with the example of an invented company, or go straight to your own.</p>
          <Button className="justify-self-start" disabled={busy} onClick={() => void finish(false)}>
            Start with my company
          </Button>
        </>
      )}
      {fault && <p role="alert">{fault}</p>}
    </Guide>
  );
}

function ComputerStep({ size, onSize }: { size: Size | null; onSize: (size: Size) => void }) {
  const [pc, setPc] = useState<Computer | null>(null);
  const [fault, setFault] = useState("");
  const heavy = useDesk((s) => s.prefs?.heavy_dir);
  useEffect(() => {
    void call<Computer>("computer")
      .then((found) => {
        setPc(found);
        if (!size) onSize(found.suggested);
      })
      .catch((e: unknown) => setFault(String(e)));
    // Asked again when another drive was chosen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [heavy]);
  const place = (command: string) => {
    setFault("");
    void call<Prefs>(command).then((prefs) => useDesk.setState({ prefs })).catch((e: unknown) => setFault(String(e)));
  };
  if (!pc) return fault ? <p role="alert">{fault}</p> : <Loading>Looking at this computer</Loading>;
  return (
    <>
      <Checks pc={pc} />
      <SizeChoice value={size ?? pc.suggested} onChange={onSize} pc={pc} />
      <div className="grid gap-3 border-t pt-5">
        <p>
          The large parts go to <span className="break-all">{pc.disk}</span>
        </p>
        <div className="flex flex-wrap gap-3">
          <Button onClick={() => place("heavy_choose")}>Choose another drive</Button>
          {heavy && (
            <Button look="plain" onClick={() => place("heavy_usual")}>
              Use the usual place
            </Button>
          )}
        </div>
        {fault && <p role="alert">{fault}</p>}
      </div>
      <p className="text-muted">You can change the size later.</p>
    </>
  );
}
