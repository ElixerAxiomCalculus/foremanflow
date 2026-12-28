import type { ReportBlock } from "@/api/events";
import { useSource } from "../run/SourceSheet";
import type { MetricRow } from "./model";

const number = (text?: string) => {
  const n = Number(text?.replace(/[^\d.-]/g, ""));
  return text && Number.isFinite(n) ? n : null;
};

/** Value, range and raw value on one ruled line; the words are the backend's. */
function Ruler({ row }: { row: MetricRow }) {
  const [value, low, high, raw] = [row.value, row.low, row.high, row.raw].map(number);
  if (value === null || low === null || high === null) return null;
  const all = [value, low, high, ...(raw === null ? [] : [raw])];
  const [from, to] = [Math.min(...all), Math.max(...all)];
  const x = (n: number) => 8 + ((n - from) / (to - from || 1)) * 184;
  return (
    <svg viewBox="0 0 200 34" className="mt-4 w-full max-w-[320px]" aria-hidden>
      <path d="M0 17H200" stroke="var(--line)" />
      <path className="pen-stroke" pathLength={1} d={`M${x(low)} 10V24M${x(low)} 17H${x(high)}M${x(high)} 10V24`} stroke="var(--ink)" strokeWidth="1.5" fill="none" />
      {raw !== null && <circle cx={x(raw)} cy="17" r="4" fill="var(--surface)" stroke="var(--ink)" strokeWidth="1.5" />}
      <path d={`M${x(value)} 8 ${x(value) + 9} 17 ${x(value)} 26 ${x(value) - 9} 17z`} fill="var(--red)" className="plot-in" />
    </svg>
  );
}

export function Metric({ block }: { block: ReportBlock }) {
  const source = useSource();
  const refs = (block.content.references ?? []) as string[];
  const rows = (block.content.rows ?? []) as MetricRow[];
  return (
    <section aria-label={block.title} className="flex h-full flex-col rounded-card border bg-surface p-5 md:p-7">
      <h3 className="text-xl">{block.title}</h3>
      {rows.map((r) => (
        <button key={r.label} type="button" disabled={!refs.length} onClick={() => source.list(block.title, refs)} className="mt-3 flex flex-1 flex-col items-stretch justify-start rounded-xl text-left">
          {r.label !== block.title && <span className="block text-muted">{r.label}</span>}
          <span className={`figures block leading-none ${r.value.length > 6 ? "mt-2 text-[40px]" : "text-[72px]"}`}>{r.value}</span>
          <Ruler row={r} />
          <span className="figures mt-3 block text-muted">
            {r.low && r.high && (
              <span className="block">
                Range {r.low} to {r.high}
              </span>
            )}
            {r.raw && <span className="block">Raw value {r.raw}</span>}
          </span>
          {refs.length > 0 && <span className="mt-3 block underline underline-offset-4">Open the source</span>}
        </button>
      ))}
    </section>
  );
}
