import { type ReactNode, useRef, useState } from "react";
import { useSize } from "@/app/hooks";

export interface Margin {
  top: number;
  right: number;
  bottom: number;
  left: number;
}
interface Props<L> {
  label: string;
  /** How many marks can be read, and how many the up and down keys jump over. */
  count: number;
  row?: number;
  margin: (width: number) => Margin;
  height: (width: number) => number;
  layout: (w: number, h: number) => L;
  near: (layout: L, x: number, y: number) => number | null;
  tip: (layout: L, at: number) => { x: number; y: number; body: ReactNode };
  children: (layout: L, w: number, h: number, picked: number | null) => ReactNode;
}

/** Drawing area of every chart: size, keys, touch, and the slip beside a mark. */
export function Plot<L>({ label, count, row = 1, margin, height, layout, near, tip, children }: Props<L>) {
  const box = useRef<HTMLDivElement>(null);
  const { width } = useSize(box);
  const [picked, setPicked] = useState<number | null>(null);
  const m = margin(width);
  const total = Math.round(height(width));
  const w = width - m.left - m.right;
  const h = total - m.top - m.bottom;
  const plan = w > 0 ? layout(w, h) : null;
  const slip = plan && picked !== null && picked < count ? tip(plan, picked) : null;
  const point = (e: React.PointerEvent<HTMLDivElement>) => {
    const at = e.currentTarget.getBoundingClientRect();
    if (plan) setPicked(near(plan, e.clientX - at.left - m.left, e.clientY - at.top - m.top));
  };
  return (
    <div
      ref={box}
      role="group"
      tabIndex={0}
      aria-label={`${label} Use the arrow keys to read the values.`}
      className="relative w-full rounded-lg"
      style={{ height: total }}
      onKeyDown={(e) => {
        const by = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: row, ArrowUp: -row }[e.key];
        if (e.key === "Escape") setPicked(null);
        if (!by) return;
        e.preventDefault();
        setPicked((now) => (now === null ? (by > 0 ? 0 : count - 1) : (now + by + count) % count));
      }}
      onBlur={() => setPicked(null)}
      onPointerLeave={() => setPicked(null)}
      onPointerMove={point}
      onPointerDown={point}
    >
      {plan && (
        <svg width={width} height={total} className="overflow-visible" aria-hidden data-chart>
          <g transform={`translate(${m.left} ${m.top})`}>{children(plan, w, h, picked)}</g>
        </svg>
      )}
      <div
        role="status"
        className="figures pointer-events-none absolute z-1 w-max max-w-72 rounded-xl border border-muted bg-ground px-3.5 py-2.5 text-sm empty:hidden"
        style={
          slip
            ? { top: Math.max(0, slip.y + m.top - 96), ...(slip.x > w / 2 ? { right: w - slip.x + m.right + 16 } : { left: slip.x + m.left + 16 }) }
            : undefined
        }
      >
        {slip?.body}
      </div>
    </div>
  );
}
