import { ChevronDown, CircleAlert, Hand } from "lucide-react";
import { useEffect, useState } from "react";
import { transport } from "@/api/transport";
import { Button } from "@/components/ui/Button";
import { ACTIVITY } from "@/content/steps";
import { passName, type Progress, type StepState, summary } from "./progress";

export type Names = Record<string, string>;

function Mark({ state }: { state: StepState["state"] }) {
  const look = {
    idle: "size-2 border border-muted",
    active: "size-3.5 bg-red",
    waiting: "size-3.5 border-2 border-red bg-ground",
    done: "size-2.5 bg-ink",
    stopped: "size-3.5 border-2 border-red bg-red",
  }[state];
  return <span className={`relative z-1 rounded-full transition-all duration-250 ${look}`} />;
}

const WORDS = { ok: "finished", partial: "partial data", failed: "failed", needs_human: "needs a decision" };

function Agents({ step, names }: { step: StepState; names: Names }) {
  return (
    <ul className="mt-2 grid gap-1 pb-1">
      {step.agents.map((a) => (
        <li key={a.id} className="flex items-center gap-2">
          <span>{names[a.id] ?? a.id}</span>
          <span className="ml-auto inline-flex items-center gap-1.5 text-muted">
            {a.status === "failed" && <CircleAlert size={15} className="text-red" aria-hidden />}
            {a.status === "needs_human" && <Hand size={15} className="text-ink" aria-hidden />}
            {WORDS[a.status]}
          </span>
        </li>
      ))}
    </ul>
  );
}

const ENDS: Record<string, string> = { failed: "Failed here", cancelled: "Stopped here", rejected: "Rejected here" };

function Line({ step, reached, names, status }: { step: StepState; reached: boolean; names: Names; status: string }) {
  const [open, setOpen] = useState(false);
  const pass = passName(step.passes);
  const now = step.last
    ? `${ACTIVITY[step.last.split(".")[0]]} · ${names[step.last] ?? step.last}`
    : "At work";
  const below = { idle: "", active: now, waiting: "Waiting for your decision", done: summary(step), stopped: ENDS[status] ?? "Ended here" }[step.state];
  const head = (
    <>
      <span className={step.state === "idle" ? "text-muted" : ""}>{step.name}</span>
      {pass && <span className="text-muted">{pass}</span>}
    </>
  );
  return (
    <li className="group relative grid grid-cols-[28px_1fr] gap-x-3" aria-current={step.state === "active" ? "step" : undefined}>
      <span className="absolute top-3 bottom-[-12px] left-[13px] w-px bg-line group-last:hidden" />
      <span
        className="absolute top-3 bottom-[-12px] left-[12.5px] w-0.5 origin-top bg-red transition-transform duration-500 ease-in-out group-last:hidden"
        style={{ transform: `scaleY(${reached ? 1 : 0})` }}
      />
      <span className="grid h-6 place-items-center">
        <Mark state={step.state} />
      </span>
      <div className="min-w-0 pb-2.5">
        {step.state === "done" && step.agents.length ? (
          <button
            type="button"
            onClick={() => setOpen(!open)}
            aria-expanded={open}
            className="relative flex w-full items-baseline gap-2.5 text-left before:absolute before:-inset-y-2 before:inset-x-0"
          >
            {head}
            <ChevronDown size={16} strokeWidth={1.5} aria-hidden className={`ml-auto shrink-0 self-center text-muted transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
          </button>
        ) : (
          <p className="flex items-baseline gap-2.5">{head}</p>
        )}
        {below && (
          <p className="figures flex items-center gap-2 text-muted">
            {step.state === "stopped" && <CircleAlert size={16} className="shrink-0 text-red" aria-hidden />}
            {below}
          </p>
        )}
        {open && <Agents step={step} names={names} />}
      </div>
    </li>
  );
}

const TITLES: Record<string, string> = { finished: "Run finished", failed: "Run failed", cancelled: "Run stopped", rejected: "Run rejected", waiting: "Run waits for you", queued: "Run in the queue" };

const clock = (from: string | null, to: string | null) => {
  const s = from && to ? Math.max(0, Math.floor((Date.parse(to) - Date.parse(from)) / 1000)) : 0;
  if (s >= 3600) return `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

/** The time now, once a second while it is needed. */
function useNow(on: boolean) {
  const [now, setNow] = useState(() => new Date().toISOString());
  useEffect(() => {
    if (!on) return;
    const beat = setInterval(() => setNow(new Date().toISOString()), 1000);
    return () => clearInterval(beat);
  }, [on]);
  return now;
}

interface TreeProps {
  progress: Progress;
  names: Names;
  live?: boolean;
  fold?: boolean;
}

export function ProgressTree({ progress, names, live = false, fold = false }: TreeProps) {
  const recorded = transport().mode === "recorded";
  const now = useNow(live && !recorded);
  const [open, setOpen] = useState(false);
  const over = fold && progress.status === "finished";
  const at = progress.steps.findLastIndex((s) => s.state !== "idle");
  const current = progress.steps.find((s) => s.state === "active" || s.state === "waiting");
  return (
    <section aria-label="Progress of the run">
      <p className="mb-4 flex justify-between text-muted">
        <span>{TITLES[progress.status] ?? "Run in progress"}</span>
        <span className="figures">{clock(progress.begun, live && !recorded ? now : progress.latest)} elapsed</span>
      </p>
      {over && (
        <Button fit="tight" look="plain" className="-ml-2.5" aria-expanded={open} onClick={() => setOpen(!open)}>
          <ChevronDown size={16} strokeWidth={1.5} aria-hidden className={`transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
          {open ? "Hide the 13 steps" : "Show the 13 steps"}
        </Button>
      )}
      <ol hidden={over && !open} className={over ? "mt-3" : ""}>
        {progress.steps.map((s, i) => (
          <Line key={s.step} step={s} reached={i < at} names={names} status={progress.status} />
        ))}
      </ol>
      <p className="sr-only" aria-live="polite">
        {current ? `Step ${current.step} of 13: ${current.name}${current.state === "waiting" ? ", waiting for your decision" : ""}` : progress.status}
      </p>
    </section>
  );
}
