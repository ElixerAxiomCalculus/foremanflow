import { CircleAlert, KeyRound, PlugZap } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Fault } from "@/api/client";
import { useSession } from "@/api/session";
import { inApp } from "@/app/desk";
import { Button } from "./Button";
import { Field, Input } from "./Field";

/** A pen that goes to and fro; it claims no amount of progress. */
export function Loading({ children = "Loading" }: { children?: string }) {
  return (
    <div role="status" className="grid justify-items-center gap-4 py-12 text-muted">
      <svg viewBox="0 0 120 16" className="w-32" aria-hidden>
        <path d="M2 8h116" stroke="var(--line)" />
        <path d="M0 2v12" stroke="var(--ink)" strokeWidth="2" className="wander" />
      </svg>
      {children}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="grid justify-items-center gap-3 rounded-card border border-dashed px-6 py-12 text-center">
      <p className="text-xl">{title}</p>
      {children && <div className="grid max-w-prose justify-items-center gap-4 text-muted">{children}</div>}
    </div>
  );
}

function TokenForm({ onRetry }: { onRetry?: () => void }) {
  const [value, setValue] = useState("");
  const setToken = useSession((s) => s.setToken);
  return (
    <form
      className="mt-3 flex flex-wrap items-end gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        setToken(value.trim());
        onRetry?.();
      }}
    >
      <Field label="Access token" hint="Kept in memory only, until this page is closed.">
        {(p) => <Input {...p} type="password" autoComplete="off" value={value} onChange={(e) => setValue(e.target.value)} />}
      </Field>
      <Button type="submit" className="mb-7">
        Use this token
      </Button>
    </form>
  );
}

/** Every fault of a request, with what can be done about it. */
export function Trouble({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const fault = error instanceof Fault ? error : null;
  const code = fault?.code ?? "unknown";
  const token = useSession((s) => s.token);
  const Icon = code === "offline" ? PlugZap : code === "unauthorised" ? KeyRound : CircleAlert;
  return (
    <div role="alert" className="flex gap-4 rounded-card border bg-surface p-5 text-left">
      <Icon size={20} strokeWidth={1.5} className="mt-0.5 shrink-0 text-red" aria-hidden />
      <div className="min-w-0 flex-1">
        <p>
          {code === "offline"
            ? "No answer. The service is off, does not accept this address, or failed while it answered."
            : code === "unauthorised"
              ? token
                ? "The service did not accept this access token."
                : "The service needs an access token."
              : `Error: ${error instanceof Error ? error.message : "something went wrong"}`}
        </p>
        {code === "offline" && inApp && <p className="mt-1 text-muted">It starts again by itself. Wait a few seconds.</p>}
        {code === "offline" && !inApp && (
          <p className="mt-1 text-muted">
            Start it in the folder <span className="text-ink">backend</span> with <span className="text-ink">uv run python -m app.main</span>. It
            answers at {useSession.getState().base} and accepts this page only at http://localhost:3000.
          </p>
        )}
        {fault && fault.problems.length > 0 && (
          <ul className="mt-2 grid gap-1 text-muted">
            {fault.problems.map((p, i) => (
              <li key={i}>
                {p.field ? `${p.field}: ` : ""}
                {p.problem}
              </li>
            ))}
          </ul>
        )}
        {code === "internal_error" && fault?.requestId && <p className="mt-1 text-muted">Request number for the log: {fault.requestId}</p>}
        {code === "unauthorised" ? (
          <TokenForm onRetry={onRetry} />
        ) : (
          onRetry && (
            <Button className="mt-4" onClick={onRetry}>
              Try again
            </Button>
          )
        )}
      </div>
    </div>
  );
}

/** Stamp for invented data. */
export const Stamp = ({ children = "Synthetic data" }: { children?: string }) => (
  <span className="inline-block shrink-0 -rotate-2 rounded-md border-2 border-ink px-3 py-1">{children}</span>
);
