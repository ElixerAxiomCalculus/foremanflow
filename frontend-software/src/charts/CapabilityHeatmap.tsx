import { useId } from "react";
import { Plot } from "./Plot";
import { type ChartContent, Hatch, KeyItem, wrap } from "./shared";

interface Row {
  firm: string;
  capability: string;
  level: number | null;
  text: string;
}
/** Space between the lines for the levels 0 to 4; level 0 has no line. */
const GAPS = [0, 11, 7, 4.6, 2.6];
const CELL = 46;
const LEFT = 208;

function Cell({ level, size, id }: { level: number | null; size: number; id: string }) {
  if (level === null) return <rect width={size} height={size} fill="none" stroke="var(--line)" strokeDasharray="3 3" />;
  return <rect width={size} height={size} fill={GAPS[level] ? `url(#${id}${level})` : "none"} stroke="var(--ink)" />;
}
const Hatches = ({ id }: { id: string }) => GAPS.map((gap, level) => (gap ? <Hatch key={level} id={`${id}${level}`} gap={gap} wide={0.6} /> : null));

export function HeatmapKey() {
  const id = useId();
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-muted">
      {[0, 1, 2, 3, 4].map((level) => (
        <KeyItem
          key={level}
          mark={
            <g transform="translate(-8 -8)">
              <Hatches id={id} />
              <Cell level={level} size={16} id={id} />
            </g>
          }
        >
          {`Level ${level}`}
        </KeyItem>
      ))}
      <KeyItem
        mark={
          <text textAnchor="middle" dy="0.36em" fontSize="15" fill="var(--ink)">
            ?
          </text>
        }
      >
        No evidence
      </KeyItem>
    </ul>
  );
}

/** Capabilities against firms; denser hatching is a higher level. */
export function CapabilityHeatmap({ content }: { content: ChartContent }) {
  const id = useId();
  const rows = content.rows as unknown as Row[];
  const firms = [...new Set(rows.map((r) => r.firm))];
  const skills = [...new Set(rows.map((r) => r.capability))];
  const cells = skills.flatMap((s) => firms.map((f) => rows.find((r) => r.firm === f && r.capability === s) ?? { firm: f, capability: s, level: null, text: "?" }));
  const place = (i: number, step: number) => ({ x: (i % firms.length) * step, y: Math.floor(i / firms.length) * CELL });
  // The names lean to the right, so the longest one sets the free space above and beside the grid.
  const longest = Math.max(8, ...firms.flatMap((f) => wrap(f, 24)).map((line) => line.length));
  const [top, right] = [longest * 6.6 + 28, longest * 5.6];
  return (
    <div className="overflow-x-auto">
      <div style={{ minWidth: LEFT + firms.length * 34 + right }}>
        <Plot
          label={content.alt}
          count={cells.length}
          row={firms.length}
          margin={() => ({ top, right, bottom: 6, left: LEFT })}
          height={() => top + 6 + skills.length * CELL}
          layout={(w) => Math.min(CELL, w / firms.length)}
          near={(step, x, y) => {
            const [c, r] = [Math.floor(x / step), Math.floor(y / CELL)];
            return c >= 0 && r >= 0 && c < firms.length && r < skills.length ? r * firms.length + c : null;
          }}
          tip={(step, i) => ({
            x: place(i, step).x + step / 2,
            y: place(i, step).y + CELL + 30,
            body: (
              <>
                <p>{cells[i].firm}</p>
                <p className="text-muted">{cells[i].capability}</p>
                <p>{cells[i].level === null ? "No evidence" : `Level ${cells[i].text}`}</p>
              </>
            ),
          })}
        >
          {(step, _w, _h, picked) => (
            <g className="figures" fontSize="14.5">
              <Hatches id={id} />
              {firms.map((f, c) => (
                <text key={f} transform={`translate(${c * step + step / 2 - 2} -12) rotate(-50)`} fill={c === 0 && f === "Company" ? "var(--red)" : "var(--ink)"}>
                  {wrap(f, 24).map((line, i, all) => (
                    <tspan key={line} x={0} dy={i ? 16 : (1 - all.length) * 8}>
                      {line}
                    </tspan>
                  ))}
                </text>
              ))}
              {skills.map((s, r) => (
                <text key={s} x={-LEFT} y={r * CELL + CELL / 2} dy="0.2em" fill="var(--ink)">
                  {wrap(s, 27).map((line, i, all) => (
                    <tspan key={line} x={-LEFT} dy={i ? 17 : (1 - all.length) * 8.5}>
                      {line}
                    </tspan>
                  ))}
                </text>
              ))}
              {cells.map((cell, i) => {
                const { x, y } = place(i, step);
                const size = Math.min(step, CELL) - 6;
                return (
                  <g key={i} transform={`translate(${x + 3} ${y + 3})`} className="plot-in" style={{ animationDelay: `${i * 12}ms` }}>
                    <Cell level={cell.level} size={size} id={id} />
                    {cell.level === null && (
                      <text x={size / 2} y={size / 2} dy="0.36em" textAnchor="middle" fill="var(--muted)">
                        ?
                      </text>
                    )}
                    {i === picked && <rect x="-3" y="-3" width={size + 6} height={size + 6} fill="none" stroke="var(--ink)" strokeWidth="2" />}
                  </g>
                );
              })}
            </g>
          )}
        </Plot>
      </div>
    </div>
  );
}
