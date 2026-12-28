import { type ReactNode, useEffect, useRef, useState } from "react";
import { useSize } from "@/app/hooks";

/** True from the first time the element is on screen. */
export function useSeen<T extends Element>(margin = "0px 0px -15% 0px") {
  const ref = useRef<T>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    if (!ref.current || seen) return;
    const watch = new IntersectionObserver(([entry]) => entry.isIntersecting && setSeen(true), { rootMargin: margin });
    watch.observe(ref.current);
    return () => watch.disconnect();
  }, [seen, margin]);
  return [ref, seen] as const;
}

interface StrokeProps {
  d: string;
  red?: boolean;
  width?: number;
  wait?: number;
  time?: number;
  dashed?: boolean;
}

/** One pen stroke that draws itself. */
export function Stroke({ d, red, width = 1.6, wait = 0, time = 900, dashed }: StrokeProps) {
  return (
    <path
      d={d}
      pathLength={dashed ? undefined : 1}
      className={dashed ? "plot-in" : "pen-stroke"}
      style={{ "--pen-wait": `${wait}ms`, "--pen-time": `${time}ms`, animationDelay: dashed ? `${wait}ms` : undefined } as React.CSSProperties}
      strokeDasharray={dashed ? "5 5" : undefined}
      fill="none"
      stroke={red ? "var(--red)" : "var(--ink)"}
      strokeWidth={width}
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  );
}

/** A drawing that waits until it is on screen. */
export function Drawing({ viewBox, label, className, children }: { viewBox: string; label?: string; className?: string; children: ReactNode }) {
  const [ref, seen] = useSeen<SVGSVGElement>();
  return (
    <svg ref={ref} viewBox={viewBox} className={className} role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      {seen && children}
    </svg>
  );
}

interface NoteProps {
  children: string;
  /** Where the leader line ends, measured from the start of the text. */
  to: [number, number];
  className?: string;
}

/** A handwritten remark with a thin line to the thing it speaks of. */
export function MarginNote({ children, to: [x, y], className = "" }: NoteProps) {
  const [ref, seen] = useSeen<HTMLParagraphElement>();
  const from = [x < 0 ? -6 : 30, y > 0 ? 34 : -4];
  return (
    <p ref={ref} className={`note relative w-max text-2xl ${className}`}>
      {seen && (
        <svg className="pointer-events-none absolute top-0 left-0 size-px overflow-visible" aria-hidden>
          <Stroke d={`M${from[0]} ${from[1]}Q${(from[0] + x) / 2 + (y - from[1]) * 0.2} ${(from[1] + y) / 2} ${x} ${y}`} width={1.1} time={800} />
        </svg>
      )}
      {children}
    </p>
  );
}

/** A red pen circle around its parent, drawn once. */
export function RedCircle() {
  const box = useRef<HTMLDivElement>(null);
  const { width: w, height: h } = useSize(box);
  const at = (x: number, y: number) => `${((x / 100) * w).toFixed(1)} ${((y / 100) * h).toFixed(1)}`;
  return (
    <div ref={box} className="pointer-events-none absolute -inset-3 z-10" aria-hidden>
      {w > 0 && (
        <svg width={w} height={h} className="absolute overflow-visible">
          <Stroke
            d={`M${at(58, 2)}C${at(20, -3)} ${at(-2, 14)} ${at(0, 50)}C${at(2, 88)} ${at(26, 100)} ${at(54, 99)}C${at(88, 98)} ${at(102, 79)} ${at(100, 49)}C${at(98, 14)} ${at(76, -2)} ${at(40, 4)}`}
            red
            width={2.5}
            time={1200}
          />
        </svg>
      )}
    </div>
  );
}

export const SIGNATURE =
  "M4 62C28 40 40 14 52 10c10-3 2 16-6 38-6 17-14 34-22 36-9 2-8-10 6-18 16-9 34-16 46-32M34 46c12-4 24-6 34-10M74 62c4-8 10-14 16-14 5 0 0 16 4 16 6 0 9-15 16-16 6-1 2 14 7 14 7 0 9-26 19-44 5-9 10-8 7 0-6 16-14 28-12 38 1 8 9 2 14-6 3-6 7-10 11-9 5 1 0 13 6 13 7 0 10-13 17-13 5 0 1 12 7 12 9 0 16-14 28-15 18-2 34 6 66-6";
