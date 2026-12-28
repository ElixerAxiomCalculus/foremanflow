import { scaleLinear } from "d3";
import { useId } from "react";
import { Plot } from "./Plot";
import { Axis, axisTitle, clear, type ChartContent, formatOf, Hatch, KeyItem, ticksOf } from "./shared";

interface Row {
  label: string;
  value: number;
  raw: number | null;
  low: number | null;
  high: number | null;
  kind: string;
}
const LANE = 62;
const BAR = 18;
const has = (n: number | null): n is number => n != null;

export function GapKey() {
  const id = useId();
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-muted">
      <KeyItem mark={<rect x="-8" y="-5" width="16" height="10" fill="var(--ink)" />}>Yearly cost</KeyItem>
      <KeyItem
        mark={
          <>
            <Hatch id={id} gap={4} wide={0.7} />
            <rect x="-8" y="-5" width="16" height="10" fill={`url(#${id})`} stroke="var(--ink)" />
          </>
        }
      >
        One-time capital
      </KeyItem>
      <KeyItem mark={<path d="M-8 0H8M-8-4V4M8-4V4" stroke="var(--ink)" strokeWidth="1.5" fill="none" />}>Range</KeyItem>
    </ul>
  );
}

/** Money value of each gap, with its range below the bar. */
export function GapValues({ content }: { content: ChartContent }) {
  const id = useId();
  const rows = content.rows as unknown as Row[];
  const show = formatOf(content.spec, "value");
  const all = [0, ...rows.flatMap((r) => [r.value, r.low, r.high].filter(has))];
  const room = (Math.max(...all) - Math.min(...all) || 1) * 0.05;
  return (
    <Plot
      label={content.alt}
      count={rows.length}
      margin={() => ({ top: 4, right: 12, bottom: 72, left: 4 })}
      height={() => rows.length * LANE + 76}
      layout={(w) => scaleLinear([Math.min(...all) - room, Math.max(...all) + room], [0, w])}
      near={(_, x, y) => (x < 0 || y < 0 || y >= rows.length * LANE ? null : Math.floor(y / LANE))}
      tip={(x, i) => ({
        x: x(Math.max(0, rows[i].value)),
        y: i * LANE + LANE,
        body: (
          <>
            <p className="first-letter:uppercase">{rows[i].label}</p>
            <p className="text-muted">{rows[i].kind}</p>
            <p>Corrected: {show(rows[i].value)}</p>
            {has(rows[i].raw) && <p>Raw: {show(rows[i].raw!)}</p>}
            <p>{has(rows[i].low) && has(rows[i].high) ? `Range: ${show(rows[i].low!)} to ${show(rows[i].high!)}` : "Range: unknown"}</p>
          </>
        ),
      })}
    >
      {(x, w, h, picked) => (
        <>
          <Hatch id={id} gap={6} wide={0.8} />
          <g transform={`translate(0 ${h})`}>
            <path d={`M0 0H${w}`} stroke="var(--muted)" />
            <Axis axis="x" ticks={ticksOf(x, Math.max(3, w / 120)).filter((t) => t.at > 14 && t.at < w - 14)} length={w} label={axisTitle(content.spec, "x")} />
          </g>
          <path d={`M${x(0)} 0V${h}`} stroke="var(--muted)" />
          {rows.map((r, i) => {
            const y = i * LANE + 24;
            const range = has(r.low) && has(r.high) ? [x(r.low), x(r.high)] : null;
            return (
              <g key={`${r.label}${r.kind}`} className="figures">
                <text {...clear} y={y - 7} fontSize="14.5" fill="var(--ink)">
                  {r.label.replace(/^./, (c) => c.toUpperCase())}
                  <tspan dx="10" fill="var(--muted)">
                    {show(r.value)}
                  </tspan>
                </text>
                <rect
                  className="plot-in"
                  style={{ animationDelay: `${i * 90}ms` }}
                  x={x(Math.min(0, r.value))}
                  y={y}
                  width={Math.max(2, Math.abs(x(r.value) - x(0)))}
                  height={BAR}
                  fill={r.kind === "Yearly cost" ? "var(--ink)" : `url(#${id})`}
                  stroke="var(--ink)"
                  strokeWidth={i === picked ? 2.5 : 1.3}
                />
                {range && <path className="pen-stroke" pathLength={1} style={{ "--pen-wait": `${300 + i * 90}ms` } as React.CSSProperties} d={`M${range[0]} ${y + BAR + 5}v8m0-4H${range[1]}m0-4v8`} stroke="var(--ink)" strokeWidth="1.4" fill="none" />}
              </g>
            );
          })}
        </>
      )}
    </Plot>
  );
}
