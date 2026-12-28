import { useEffect, useState } from "react";
import { call, hear, type Part, type Size, useDesk } from "@/app/desk";
import { Button } from "@/components/ui/Button";
import { sizeOf } from "./Sizes";

const NAMES = { packages: "Python and the calculation packages", models: "Small models for documents", qwen: "The language model Qwen" };
const mb = (bytes: number) => (bytes / 1e6).toLocaleString("en-GB", { maximumFractionDigits: 0 });

function state(p: Part) {
  const amount = p.total ? `${mb(p.done)} of ${p.id === "packages" ? "about " : ""}${mb(p.total)} MB` : "";
  if (p.step === "checked") return "Checked";
  if (p.step === "checking") return "Being checked";
  if (p.step === "loading") return amount || "Begins";
  if (p.step === "paused") return amount ? `Paused at ${amount}` : "Paused";
  if (p.step === "failed") return "Stopped";
  return p.step === "needs_ollama" ? "Needs Ollama" : "Waiting";
}

/** The most that the parts here can do. */
export function reached(parts: Part[]): Size | null {
  const good = (id: Part["id"]) => parts.some((p) => p.id === id && p.step === "checked");
  if (!good("packages")) return null;
  return good("qwen") ? "qwen" : good("models") ? "full" : "basic";
}

/** Downloads with their real numbers. The shell does the work, so closing this view changes nothing. */
export function Parts({ size }: { size: Size }) {
  const { parts, running, finished, size: wanted } = useDesk((s) => s.setup);
  const kept = useDesk((s) => (s.prefs?.setup_done ? s.prefs.size : null));
  const [fault, setFault] = useState("");
  const start = (to: Size = wanted || size) => {
    setFault("");
    void call("setup_start", { size: to, repair: false }).catch((e: unknown) => setFault(String(e)));
  };
  return (
    <>
      <ul className="grid gap-5">
        {parts.map((p) => {
          const share = p.step === "checked" ? 100 : p.total ? Math.min(100, Math.round((p.done / p.total) * 100)) : 0;
          return (
            <li key={p.id}>
              <span className="figures flex justify-between gap-4">
                {NAMES[p.id]}
                <span className="text-muted">{state(p)}</span>
              </span>
              <span role="progressbar" aria-label={NAMES[p.id]} aria-valuenow={share} aria-valuetext={state(p)} className="mt-2 block h-px bg-line">
                <span className="block h-[3px] -translate-y-px bg-red" style={{ width: `${share}%` }} />
              </span>
              {p.note && (
                <p role="alert" className="mt-2">
                  {p.note}
                </p>
              )}
              {p.step === "needs_ollama" && <Ollama onReady={() => start()} />}
            </li>
          );
        })}
      </ul>
      {fault && <p role="alert">{fault}</p>}
      <div className="flex flex-wrap items-center gap-4">
        {running ? (
          <Button onClick={() => void call("setup_pause")}>Pause</Button>
        ) : (
          !finished && <Button look="main" onClick={() => start()}>{parts.length ? "Go on with the download" : "Start the download"}</Button>
        )}
        {!running && !finished && kept && wanted && wanted !== kept && (
          <Button look="plain" onClick={() => start(kept)}>
            Stay with {sizeOf(kept).name}
          </Button>
        )}
        <p className="text-muted">
          {finished ? "Every part is here and passed its check." : "You can close the window. The download goes on from here next time."}
        </p>
      </div>
    </>
  );
}

/** Uses an Ollama that is there. If there is none, the user decides. */
function Ollama({ onReady }: { onReady: () => void }) {
  const [found, setFound] = useState<"running" | "installed" | "missing" | null>(null);
  const [work, setWork] = useState("");
  const [fault, setFault] = useState("");
  const look = async () => {
    const now = await call<"running" | "installed" | "missing">("ollama_state");
    setFound(now);
    return now;
  };
  useEffect(() => {
    void call<"running" | "installed" | "missing">("ollama_state").then(setFound);
    return hear<{ done?: number; total?: number }>("ollama", (l) => l.total && setWork(`${mb(l.done ?? 0)} of ${mb(l.total)} MB`));
  }, []);
  const act = async (command: string, text: string, after: string) => {
    setFault("");
    setWork(text);
    await call(command)
      .then(() => setWork(after))
      .catch((e: unknown) => {
        setWork("");
        setFault(String(e));
      });
    void look();
  };
  const next = async () => ((await look()) === "running" ? onReady() : setFault("Ollama does not answer yet. Give it a few seconds and try again."));
  if (!found) return null;
  return (
    <div className="mt-4 grid gap-3 rounded-card border bg-surface p-5">
      {found === "missing" ? (
        <p>
          Qwen runs inside <a href="https://ollama.com" className="underline">Ollama</a>, a free program of another maker. May ForemanFlow fetch its official installer, about 2,100 MB? It checks who signed the file, and then you go through the installer yourself.
        </p>
      ) : found === "installed" ? (
        <p>Ollama is installed, but it is not running. ForemanFlow only uses it and never changes it.</p>
      ) : (
        <p>Ollama is running.</p>
      )}
      <div className="flex flex-wrap gap-3">
        {found === "missing" && (
          <Button onClick={() => void act("ollama_install", "Fetching the installer", "The installer is open. Come back here when it is done.")}>Fetch the installer</Button>
        )}
        {found === "installed" && <Button onClick={() => void act("ollama_open", "Opening", "Ollama is starting.")}>Open Ollama</Button>}
        <Button look="plain" onClick={() => void next()}>
          Look again
        </Button>
      </div>
      <p role="status" className="figures text-muted empty:hidden">
        {work}
      </p>
      {fault && <p role="alert">{fault}</p>}
    </div>
  );
}
