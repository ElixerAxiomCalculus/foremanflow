import { extent, scaleLinear } from "d3";
import { Plot } from "./Plot";
import { Axis, axisTitle, type ChartContent, KeyItem, nearest, plain, ticksOf } from "./shared";

interface Row {
  name: string;
  inputs: number;
  sales: number;
  group: string;
}
const M = { top: 34, right: 20, bottom: 54, left: 52 };
const NOTE = { w: 128, h: 30 };

function Mark({ group }: { group: string }) {
  if (group === "Company") return <path d="M0-8.5 8.5 0 0 8.5-8.5 0z" fill="var(--red)" />;
  if (group === "Leading peers") return <path d="M0-6.8 6.6 5.2H-6.6z" fill="var(--ink)" />;
  return <circle r="4.8" fill="none" stroke="var(--ink)" strokeWidth="1.4" />;
}

export function FrontierKey() {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-muted">
      {["Other peers", "Leading peers", "Company"].map((g) => (
        <KeyItem key={g} mark={<Mark group={g} />}>
          {g}
        </KeyItem>
      ))}
    </ul>
  );
}

/** The free place around the company where a note covers the fewest points. */
function notePlace(x: number, y: number, points: { x: number; y: number }[], width: number, height: number) {
  const places = [40, 64, 92, 124, 156].flatMap((far) =>
    [-150, -120, -90, -60, -30, 30, 60, 90, 150, 180, 0].map((deg) => {
      const a = (deg * Math.PI) / 180;
      const half = NOTE.w / 2 + 6;
      const cx = Math.max(half, Math.min(width - half, x + Math.cos(a) * (far + 60)));
      const cy = y + Math.sin(a) * far;
      const box = { l: cx - NOTE.w / 2, r: cx + NOTE.w / 2, t: cy - NOTE.h / 2, b: cy + NOTE.h / 2 };
      const out = box.l < 4 || box.r > width || box.t < 0 || box.b > height - 4;
      const long = (cx - x) ** 2 + (cy - y) ** 2;
      // Points that the leader line would run through count as well.
      const crossed = points.filter((p) => {
        const t = Math.max(0, Math.min(1, ((p.x - x) * (cx - x) + (p.y - y) * (cy - y)) / long));
        return t > 0.1 && Math.hypot(p.x - x - t * (cx - x), p.y - y - t * (cy - y)) < 14;
      }).length;
      const hit = points.filter((p) => p.x > box.l - 10 && p.x < box.r + 10 && p.y > box.t - 10 && p.y < box.b + 10).length;
      return { cx, cy, box, cost: (hit + crossed) * 100 + (out ? 1000 : 0) + far };
    }),
  );
  return places.reduce((a, b) => (b.cost < a.cost ? b : a));
}

function layout(rows: Row[], w: number, h: number) {
  const room = (key: "inputs" | "sales", range: [number, number]) => {
    const [low, high] = extent(rows, (r) => r[key]) as [number, number];
    return scaleLinear([low - (high - low) * 0.05, high + (high - low) * 0.05], range).nice();
  };
  const [x, y] = [room("inputs", [0, w]), room("sales", [h, 0])];
  const points = rows.map((r) => ({ ...r, x: x(r.inputs), y: y(r.sales) })).sort((a, b) => a.x - b.x);
  const own = points.find((p) => p.group === "Company");
  return {
    points,
    xTicks: ticksOf(x, Math.max(3, w / 110)),
    yTicks: ticksOf(y, 6),
    note: own ? { own, ...notePlace(own.x, own.y, points.filter((p) => p !== own), w, h) } : null,
  };
}

export function FrontierPlot({ content }: { content: ChartContent }) {
  const rows = content.rows as unknown as Row[];
  const [xName, yName] = [axisTitle(content.spec, "x"), axisTitle(content.spec, "y")];
  return (
    <Plot
      label={content.alt}
      count={rows.length}
      margin={() => M}
      height={(width) => Math.max(320, Math.min(470, width * 0.62))}
      layout={(w, h) => layout(rows, w, h)}
      near={({ points }, px, py) => nearest(points, px, py)}
      tip={({ points }, i) => ({
        ...points[i],
        body: (
          <>
            <p>{points[i].name}</p>
            <p className="text-muted">{points[i].group}</p>
            <p>
              {yName}: {plain(points[i].sales)}
            </p>
            <p>
              {xName}: {plain(points[i].inputs)}
            </p>
          </>
        ),
      })}
    >
      {({ points, xTicks, yTicks, note }, w, h, picked) => (
        <>
          <Axis axis="y" ticks={yTicks} length={w} label={yName} />
          <g transform={`translate(0 ${h})`}>
            <path d={`M0 0H${w}`} stroke="var(--muted)" />
            <Axis axis="x" ticks={xTicks} length={w} label={xName} />
          </g>
          {points.map((p, i) => (
            <g key={p.name} transform={`translate(${p.x} ${p.y})`}>
              <g className="plot-in" style={{ animationDelay: `${i * 18}ms` }}>
                <Mark group={p.group} />
              </g>
              {i === picked && <circle r="12" fill="none" stroke="var(--ink)" />}
            </g>
          ))}
          {note && (
            <g>
              <path className="pen-stroke" style={{ "--pen-wait": "800ms" } as React.CSSProperties} pathLength={1} d={leader(note)} fill="none" stroke="var(--ink)" strokeWidth="1.1" strokeLinecap="round" />
              <text x={note.cx} y={note.cy + 8} textAnchor="middle" fontFamily="var(--font-note)" fontSize="24" fill="var(--ink)" stroke="var(--surface)" strokeWidth="5" paintOrder="stroke" className="plot-in" style={{ animationDelay: "1500ms" }}>
                your company
              </text>
            </g>
          )}
        </>
      )}
    </Plot>
  );
}

/** A slightly bent line from the note to the diamond. */
function leader({ own, cx, cy, box }: { own: { x: number; y: number }; cx: number; cy: number; box: { l: number; r: number; t: number; b: number } }) {
  const sx = own.x > box.r ? box.r + 4 : own.x < box.l ? box.l - 4 : cx;
  const sy = sx === cx ? (own.y > cy ? box.b : box.t) : cy + 4;
  const d = Math.hypot(own.x - sx, own.y - sy) || 1;
  const [ex, ey] = [own.x - ((own.x - sx) / d) * 13, own.y - ((own.y - sy) / d) * 13];
  const [mx, my] = [(sx + ex) / 2 - (ey - sy) * 0.22, (sy + ey) / 2 + (ex - sx) * 0.22];
  return `M${sx} ${sy}Q${mx} ${my} ${ex} ${ey}`;
}
