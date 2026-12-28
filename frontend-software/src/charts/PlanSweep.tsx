import { extent, line, scaleLinear } from "d3";
import { Plot } from "./Plot";
import { Axis, axisTitle, type ChartContent, formatOf, KeyItem, nearest, ticksOf } from "./shared";

interface Row {
  sales: number;
  score: number;
}
interface Rule {
  level: number;
  text: string;
}

/** Best practice, as the backend put it into the drawing. */
function ruleOf(content: ChartContent): Rule | undefined {
  const layers = (content.spec.layer ?? []) as { data?: { values?: Partial<Rule>[] } }[];
  return layers.flatMap((l) => l.data?.values ?? []).find((v): v is Rule => typeof v.level === "number" && typeof v.text === "string");
}

export function SweepKey({ content }: { content: ChartContent }) {
  const rule = ruleOf(content);
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-muted">
      <KeyItem
        mark={
          <>
            <path d="M-9 0H9" stroke="var(--ink)" strokeWidth="1.6" />
            <circle r="3.5" fill="var(--ink)" />
          </>
        }
      >
        Your inputs, unchanged
      </KeyItem>
      {rule && <KeyItem mark={<path d="M-9 0H9" stroke="var(--ink)" strokeWidth="1.6" strokeDasharray="4 3" />}>{rule.text}</KeyItem>}
    </ul>
  );
}

/** The raw score at rising sales, drawn in one stroke. */
export function PlanSweep({ content }: { content: ChartContent }) {
  const rows = content.rows as unknown as Row[];
  const rule = ruleOf(content);
  const [xName, yName] = [axisTitle(content.spec, "x"), axisTitle(content.spec, "y")];
  const [sales, score] = [formatOf(content.spec, "sales"), formatOf(content.spec, "score")];
  return (
    <Plot
      label={content.alt}
      count={rows.length}
      margin={() => ({ top: 34, right: 16, bottom: 54, left: 52 })}
      height={(width) => Math.max(300, Math.min(400, width * 0.5))}
      layout={(w, h) => {
        const x = scaleLinear(extent(rows, (r) => r.sales) as [number, number], [8, w - 8]).nice();
        const y = scaleLinear(extent([...rows.map((r) => r.score), ...(rule ? [rule.level] : [])]) as [number, number], [h, 0]).nice();
        return { x, y, points: rows.map((r) => ({ x: x(r.sales), y: y(r.score) })) };
      }}
      near={({ points }, px, py) => nearest(points, px, py, 60)}
      tip={({ points }, i) => ({
        ...points[i],
        body: (
          <>
            <p>
              {yName}: {score(rows[i].score)}
            </p>
            <p>
              {xName}: {sales(rows[i].sales)}
            </p>
          </>
        ),
      })}
    >
      {({ x, y, points }, w, h, picked) => (
        <>
          <Axis axis="y" ticks={ticksOf(y, 6)} length={w} label={yName} />
          <g transform={`translate(0 ${h})`}>
            <path d={`M0 0H${w}`} stroke="var(--muted)" />
            <Axis axis="x" ticks={ticksOf(x, Math.max(3, w / 110))} length={w} label={xName} />
          </g>
          {rule && <path d={`M0 ${y(rule.level)}H${w}`} stroke="var(--ink)" strokeWidth="1.6" strokeDasharray="6 5" />}
          <path className="pen-stroke" style={{ "--pen-time": "1400ms" } as React.CSSProperties} pathLength={1} d={line<{ x: number; y: number }>((p) => p.x, (p) => p.y)(points) ?? ""} fill="none" stroke="var(--ink)" strokeWidth="1.8" />
          {points.map((p, i) => (
            <circle key={i} cx={p.x} cy={p.y} r={i === picked ? 7 : 4} fill="var(--ink)" stroke="var(--surface)" strokeWidth="2" className="plot-in" style={{ animationDelay: `${(1400 * i) / points.length}ms` }} />
          ))}
        </>
      )}
    </Plot>
  );
}
