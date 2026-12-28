import { scaleLinear } from "d3";
import { useId } from "react";
import { Plot } from "./Plot";
import { Axis, axisTitle, clear, type ChartContent, formatOf, Hatch, KeyItem, ticksOf } from "./shared";

interface Row {
  label: string;
  start: number;
  end: number;
  gap: number;
  side: "Total" | "Above peers" | "Below peers";
}
const LANE = 54;
const BAR = 18;

export function BridgeKey() {
  const id = useId();
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-muted">
      <KeyItem mark={<rect x="-8" y="-5" width="16" height="10" fill="var(--ink)" />}>Above peers</KeyItem>
      <KeyItem
        mark={
          <>
            <Hatch id={id} gap={4} wide={0.7} />
            <rect x="-8" y="-5" width="16" height="10" fill={`url(#${id})`} stroke="var(--ink)" />
          </>
        }
      >
        Below peers
      </KeyItem>
      <KeyItem mark={<rect x="-8" y="-5" width="16" height="10" fill="none" stroke="var(--ink)" strokeWidth="1.5" />}>Peer mix</KeyItem>
      <KeyItem mark={<rect x="-8" y="-5" width="16" height="10" fill="var(--red)" />}>Company</KeyItem>
    </ul>
  );
}

/** Steps from the peer mix to the company, one lane for each input. */
export function CostBridge({ content }: { content: ChartContent }) {
  const id = useId();
  const rows = content.rows as unknown as Row[];
  const signed = formatOf(content.spec, "gap");
  // A total is an amount, not a step.
  const show = (r: Row) => (r.side === "Total" ? signed(r.gap).replace("+", "") : signed(r.gap));
  const steps = rows.filter((r) => r.side !== "Total").flatMap((r) => [r.start, r.end]);
  const ends = steps.length ? steps : rows.map((r) => r.end);
  const [low, high] = [Math.min(...ends), Math.max(...ends)];
  // Steps are small beside the totals, so the axis starts just below them.
  const note = "The axis does not start at zero.";
  const from = Math.max(0, low - (high - low || high) * 0.6);
  const to = high + (high - low || high) * 0.35;
  return (
    <Plot
      label={content.alt}
      count={rows.length}
      margin={() => ({ top: 4, right: 12, bottom: 70, left: 4 })}
      height={() => rows.length * LANE + 74}
      layout={(w) => scaleLinear([from, to], [0, w])}
      near={(_, x, y) => (x < 0 || y < 0 || y >= rows.length * LANE ? null : Math.floor(y / LANE))}
      tip={(x, i) => ({
        x: x(Math.max(rows[i].start || from, rows[i].end)),
        y: i * LANE + LANE,
        body: (
          <>
            <p className="first-letter:uppercase">{rows[i].label}</p>
            <p className="text-muted">{rows[i].side}</p>
            <p>{show(rows[i])}</p>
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
            {from > 0 && (
              <text y="66" fontSize="13.5" fill="var(--muted)">
                {note}
              </text>
            )}
          </g>
          {rows.slice(0, -1).map((r, i) => (
            <path key={r.label} d={`M${x(r.end)} ${i * LANE + 26 + BAR}v${LANE - BAR}`} stroke="var(--muted)" strokeDasharray="2 3" />
          ))}
          {rows.map((r, i) => {
            const total = r.side === "Total";
            const left = x(total ? from : Math.min(r.start, r.end));
            const right = x(total ? r.end : Math.max(r.start, r.end));
            const own = total && i === rows.length - 1;
            const y = i * LANE + 26;
            const fill = own ? "var(--red)" : total ? "none" : r.side === "Above peers" ? "var(--ink)" : `url(#${id})`;
            return (
              <g key={r.label} className="figures">
                <g className="plot-in" style={{ animationDelay: `${i * 90}ms` }}>
                  <text {...clear} y={y - 7} fontSize="14.5" fill="var(--ink)">
                    {r.label.replace(/^./, (c) => c.toUpperCase())}
                    <tspan dx="10" fill="var(--muted)">
                      {show(r)}
                    </tspan>
                  </text>
                  <rect x={left} y={y} width={Math.max(2, right - left)} height={BAR} fill={fill} stroke={own ? "var(--red)" : "var(--ink)"} strokeWidth={i === picked ? 2.5 : 1.3} />
                  {total && from > 0 && <path d={`M${left + 12} ${y + BAR + 4}l8 ${-BAR - 8}m6 0l-8 ${BAR + 8}`} stroke="var(--surface)" strokeWidth="3" />}
                </g>
              </g>
            );
          })}
        </>
      )}
    </Plot>
  );
}
