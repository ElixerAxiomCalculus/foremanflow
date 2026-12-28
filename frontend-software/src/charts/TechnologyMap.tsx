import { extent, scaleLinear } from "d3";
import { Plot } from "./Plot";
import { Axis, axisTitle, type ChartContent, KeyItem, plain, ticksOf } from "./shared";

interface Row {
  firm: string;
  name: string;
  score: number;
  low: number;
  high: number;
}

const Span = ({ from, to, own }: { from: number; to: number; own: boolean }) => (
  <>
    <path d={`M${from}-5V5M${from} 0H${to}M${to}-5V5`} stroke={own ? "var(--red)" : "var(--ink)"} strokeWidth={own ? 2.6 : 1.4} fill="none" />
    {own && <path d={`M${from}-8 ${from + 8} 0 ${from} 8 ${from - 8} 0z`} fill="var(--red)" />}
  </>
);

export function MapKey() {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-muted">
      <KeyItem mark={<path d="M-8-4V4M-8 0H8M8-4V4" stroke="var(--ink)" strokeWidth="1.4" fill="none" />}>Peers, from lowest to highest possible maturity</KeyItem>
      <KeyItem mark={<path d="M0-7 7 0 0 7-7 0z" fill="var(--red)" />}>Company</KeyItem>
    </ul>
  );
}

/** Raw cost score of each firm against its range of maturity. */
export function TechnologyMap({ content }: { content: ChartContent }) {
  const rows = [...(content.rows as unknown as Row[])].sort((a, b) => b.score - a.score);
  const [xName, yName] = [axisTitle(content.spec, "x"), axisTitle(content.spec, "y")];
  const [low, high] = extent(rows, (r) => r.score) as [number, number];
  const room = (high - low || 0.1) * 0.12;
  return (
    <Plot
      label={content.alt}
      count={rows.length}
      margin={() => ({ top: 34, right: 16, bottom: 54, left: 52 })}
      height={(width) => Math.max(300, Math.min(420, width * 0.5))}
      layout={(w, h) => ({ x: scaleLinear([0, 1], [0, w]), y: scaleLinear([low - room, high + room], [h, 0]) })}
      near={({ x, y }, px, py) => {
        const gaps = rows.map((r) => Math.hypot(Math.max(x(r.low) - px, 0, px - x(r.high)), y(r.score) - py));
        const best = gaps.indexOf(Math.min(...gaps));
        return gaps[best] < 24 ? best : null;
      }}
      tip={({ x, y }, i) => ({
        x: x(rows[i].low),
        y: y(rows[i].score),
        body: (
          <>
            <p>{rows[i].name}</p>
            <p>
              {yName}: {plain(rows[i].score)}
            </p>
            <p>
              Maturity from {plain(rows[i].low)} to {plain(rows[i].high)}
            </p>
          </>
        ),
      })}
    >
      {({ x, y }, w, h, picked) => (
        <>
          <Axis axis="y" ticks={ticksOf(y, 6)} length={w} label={yName} />
          <g transform={`translate(0 ${h})`}>
            <path d={`M0 0H${w}`} stroke="var(--muted)" />
            <Axis axis="x" ticks={ticksOf(x, w > 420 ? 10 : 5)} length={w} label={xName} />
          </g>
          {rows.map((r, i) => (
            <g key={r.firm} transform={`translate(0 ${y(r.score)})`}>
              <g className="plot-in" style={{ animationDelay: `${i * 60}ms` }}>
                <Span from={x(r.low)} to={x(r.high)} own={r.firm === "company"} />
              </g>
              {i === picked && <rect x={x(r.low) - 10} y="-11" width={x(r.high) - x(r.low) + 20} height="22" rx="6" fill="none" stroke="var(--ink)" />}
            </g>
          ))}
        </>
      )}
    </Plot>
  );
}
