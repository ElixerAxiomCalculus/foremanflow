import { useRef } from "react";
import type { RunEvent } from "@/api/events";
import { useSize } from "@/app/hooks";
import { SUBSYSTEMS } from "@/content/steps";

const GAP = 7;

/** Recorder paper: one tick for each report of an agent, in the order they came. */
export function Tape({ events }: { events: RunEvent[] }) {
  const box = useRef<HTMLDivElement>(null);
  const { width } = useSize(box);
  const names = width < 520 ? 0 : 190;
  const room = Math.max(0, Math.floor((width - names - 40) / GAP));
  const reports = events.flatMap((e, i) => (e.kind === "agent" && e.agent_id ? [{ i, module: Number(e.agent_id.slice(1, 3)), status: e.status }] : []));
  const seen = reports.slice(-room);
  const lane = names ? 34 : 46;
  const height = SUBSYSTEMS.length * lane;
  const pen = names + 12 + seen.length * GAP;
  return (
    <figure className="rounded-card border bg-surface p-5 md:p-7">
      <figcaption className="mb-5">
        <h3 className="text-xl">Recorder</h3>
        <p className="text-muted">One tick for each agent that reported. Short ticks had partial data.</p>
      </figcaption>
      <div ref={box} role="img" aria-label={`${reports.length} agent reports so far`}>
        {width > 0 && (
          <svg width={width} height={height}>
            {SUBSYSTEMS.map(({ name, to }, at) => {
              const from = at ? SUBSYSTEMS[at - 1].to + 1 : 1;
              const y = at * lane + (names ? lane / 2 : lane - 11);
              return (
                <g key={name}>
                  <text y={names ? y : y - 16} dy={names ? "0.35em" : 0} fill="var(--muted)" fontSize="14.5">
                    {name}
                  </text>
                  <path d={`M${names} ${y}H${width}`} stroke="var(--line)" />
                  {seen.map((r, i) => {
                    if (r.module < from || r.module > to) return null;
                    const x = names + 12 + i * GAP;
                    if (r.status === "failed" || r.status === "needs_human")
                      return <path key={r.i} className="plot-in" d={`M${x - 4} ${y - 4}l8 8m0-8-8 8`} stroke="var(--red)" strokeWidth="2" />;
                    const half = r.status === "partial" ? 4 : 10;
                    return <path key={r.i} className="plot-in" d={`M${x} ${y - half}v${half * 2}`} stroke="var(--ink)" strokeWidth="2" />;
                  })}
                </g>
              );
            })}
            <path d={`M${pen} 0V${height}`} stroke="var(--red)" strokeWidth="1.5" />
          </svg>
        )}
      </div>
    </figure>
  );
}
