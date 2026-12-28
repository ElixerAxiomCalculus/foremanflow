import { format, type ScaleLinear } from "d3";
import type { ReactNode } from "react";

type Json = Record<string, unknown>;
export interface ChartContent {
  chart?: string;
  rows: Json[];
  alt: string;
  references: string[];
  spec: Json;
}

const layers = (spec: Json): Json[] => (Array.isArray(spec.layer) ? spec.layer : [spec]);

/** Axis title with its unit, as the backend wrote it. */
export function axisTitle(spec: Json, axis: "x" | "y"): string {
  for (const layer of layers(spec)) {
    const title = ((layer.encoding as Json | undefined)?.[axis] as Json | undefined)?.title;
    if (typeof title === "string") return title;
  }
  return "";
}

/** Writes a figure in the format that the backend set for this field. */
export function formatOf(spec: Json, field: string): (n: number) => string {
  for (const layer of layers(spec)) {
    const tips = (layer.encoding as Json | undefined)?.tooltip;
    const own = (Array.isArray(tips) ? (tips as Json[]) : []).find((t) => t.field === field && typeof t.format === "string");
    if (own) return (n) => format(own.format as string)(n).replace("−", "-");
  }
  return plain;
}

export const ticksOf = (scale: ScaleLinear<number, number>, count: number) => scale.ticks(count).map((t) => ({ at: scale(t), text: scale.tickFormat()(t).replace("−", "-") }));

/** Number of the mark that is closest to a place, if one is close. */
export function nearest(points: { x: number; y: number }[], x: number, y: number, far = 40): number | null {
  const gaps = points.map((p) => Math.hypot(p.x - x, p.y - y));
  const best = gaps.indexOf(Math.min(...gaps));
  return gaps[best] < far ? best : null;
}

/** Lines at a slant; `gap` sets how close they are. */
export function Hatch({ id, gap, ink = "var(--ink)", wide = 1.3 }: { id: string; gap: number; ink?: string; wide?: number }) {
  return (
    <pattern id={id} width={gap} height={gap} patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <path d={`M0 0V${gap}`} stroke={ink} strokeWidth={wide * 2} />
    </pattern>
  );
}

/** Takes the noise of binary fractions off a number without rounding the figure. */
export const plain = (n: number) => String(Number(n.toPrecision(12)));

/** Breaks a label into lines of at most so many letters. */
export function wrap(text: string, most: number): string[] {
  return text.split(" ").reduce<string[]>((lines, word) => {
    const last = lines.at(-1);
    if (last !== undefined && last.length + word.length < most) return [...lines.slice(0, -1), `${last} ${word}`];
    return [...lines, word];
  }, []);
}

/** Text that stays readable where a line passes behind it. */
export const clear = { stroke: "var(--surface)", strokeWidth: 5, paintOrder: "stroke" } as const;

export function Axis({ ticks, axis, length, label }: { ticks: { at: number; text: string }[]; axis: "x" | "y"; length: number; label: string }) {
  return (
    <g className="figures" fontSize="13.5" fill="var(--muted)">
      {ticks.map(({ at, text }) =>
        axis === "x" ? (
          <g key={text} transform={`translate(${at} 0)`}>
            <path d="M0 0v6" stroke="var(--muted)" />
            <text y="22" textAnchor="middle">
              {text}
            </text>
          </g>
        ) : (
          <g key={text} transform={`translate(0 ${at})`}>
            <path d="M0 0h-6" stroke="var(--muted)" />
            <path d={`M0 0h${length}`} stroke="var(--line)" />
            <text x="-12" dy="0.35em" textAnchor="end">
              {text}
            </text>
          </g>
        ),
      )}
      <text x={axis === "x" ? length : -44} y={axis === "x" ? 46 : -18} textAnchor={axis === "x" ? "end" : "start"}>
        {(axis === "x" ? wrap(label, length / 6.8) : [label]).map((part, i) => (
          <tspan key={part} x={axis === "x" ? length : -44} dy={i ? 17 : 0}>
            {part}
          </tspan>
        ))}
      </text>
    </g>
  );
}

export function KeyItem({ children, mark }: { children: string; mark: ReactNode }) {
  return (
    <li className="inline-flex items-center gap-2">
      <svg viewBox="-9 -9 18 18" className="size-4.5" aria-hidden>
        {mark}
      </svg>
      {children}
    </li>
  );
}
