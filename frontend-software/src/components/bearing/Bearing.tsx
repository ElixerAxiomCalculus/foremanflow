import { useLayoutEffect, useRef, useSyncExternalStore } from "react";
import { type SlotProps, stage } from "./stage";

/** The same bearing as flat line art, for computers without WebGL. */
function Drawing() {
  return (
    <svg viewBox="-150 -150 300 300" className="size-full" fill="none" stroke="var(--ink)" strokeWidth="2">
      {[140, 112, 78, 52].map((r) => (
        <circle key={r} r={r} />
      ))}
      {Array.from({ length: 11 }, (_, i) => {
        const a = (i / 11) * Math.PI * 2 - 0.6;
        const red = i === 0 ? "var(--red)" : undefined;
        return <circle key={i} cx={Math.cos(a) * 95} cy={Math.sin(a) * 95} r="17" fill={red ?? "var(--ground)"} stroke={red} />;
      })}
    </svg>
  );
}

/** An empty place for the one bearing; the newest place gets it. */
export function Bearing({ className = "", speed, cell, fps, follow, balls }: SlotProps & { className?: string }) {
  const el = useRef<HTMLDivElement>(null);
  const slot = useRef<{ el: HTMLElement; props: SlotProps } | null>(null);
  const broken = useSyncExternalStore(stage.subscribe, () => stage.broken);
  useLayoutEffect(() => {
    const mine = { el: el.current!, props: {} };
    slot.current = mine;
    stage.enter(mine);
    return () => stage.leave(mine);
  }, []);
  useLayoutEffect(() => {
    slot.current!.props = { speed, cell, fps, follow, balls };
    stage.change(slot.current!);
  }, [speed, cell, fps, follow, balls]);
  return (
    <div className={`${/\b(absolute|fixed)\b/.test(className) ? "" : "relative"} ${className}`} aria-hidden>
      <div ref={el} className="absolute inset-0" />
      {broken && <Drawing />}
    </div>
  );
}

/** The layer above all pages in which the bearing travels. Placed once, outside the router. */
export const BearingLayer = () => <div ref={(el) => stage.setLayer(el)} className="pointer-events-none fixed inset-0 z-[70] overflow-hidden" aria-hidden />;
