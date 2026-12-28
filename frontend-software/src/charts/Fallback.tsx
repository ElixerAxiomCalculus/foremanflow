import { useEffect, useRef, useState } from "react";
import type { VisualizationSpec } from "vega-embed";
import { useTheme } from "@/app/theme";
import type { ChartContent } from "./shared";

/** Replaces every colour of a drawing by a grey of our own. */
function grey(value: unknown, inks: string[], seen: Map<string, string>): unknown {
  if (typeof value === "string") {
    if (!/^#[0-9a-f]{3,8}$/i.test(value)) return value;
    if (!seen.has(value)) seen.set(value, inks[seen.size % inks.length]);
    return seen.get(value);
  }
  if (Array.isArray(value)) return value.map((v) => grey(v, inks, seen));
  if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, grey(v, inks, seen)]));
  return value;
}

/** Draws a chart that this app has no own drawing for. */
export function Fallback({ content }: { content: ChartContent }) {
  const box = useRef<HTMLDivElement>(null);
  const theme = useTheme((s) => s.theme);
  const [fault, setFault] = useState(false);
  useEffect(() => {
    let gone = false;
    let end: (() => void) | undefined;
    const draw = async () => {
      const { default: embed } = await import("vega-embed");
      if (gone || !box.current) return;
      const style = getComputedStyle(document.documentElement);
      const c = (name: string) => style.getPropertyValue(name).trim();
      const spec = Object.fromEntries(Object.entries(content.spec).filter(([key]) => !["config", "title", "background"].includes(key)));
      const text = { labelColor: c("--muted"), titleColor: c("--muted"), labelFont: "Scope One", titleFont: "Scope One", labelFontSize: 13, titleFontSize: 13, titleFontWeight: "normal" as const };
      const view = await embed(box.current, { ...(grey(spec, [c("--ink"), c("--muted")], new Map()) as VisualizationSpec), width: "container", autosize: { type: "fit-x", contains: "padding" } } as VisualizationSpec, {
        actions: false,
        // The interpreter needs no code made at run time, which the app does not allow.
        ast: true,
        renderer: "svg",
        config: { background: "transparent", font: "Scope One", view: { stroke: null }, axis: { ...text, gridColor: c("--line"), domainColor: c("--muted"), tickColor: c("--muted") }, legend: { ...text, orient: "top", title: null } },
      });
      end = () => view.finalize();
      if (gone) end();
    };
    draw().catch(() => !gone && setFault(true));
    return () => {
      gone = true;
      end?.();
    };
  }, [content, theme]);
  if (fault) return <p>Error: this drawing could not be made. The table has the same data.</p>;
  return <div ref={box} role="img" aria-label={content.alt} className="w-full" />;
}
