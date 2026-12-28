import type { ComponentType, ReactNode } from "react";
import { CapabilityHeatmap, HeatmapKey } from "./CapabilityHeatmap";
import { ChartCard } from "./ChartCard";
import { BridgeKey, CostBridge } from "./CostBridge";
import { Fallback } from "./Fallback";
import { FrontierKey, FrontierPlot } from "./FrontierPlot";
import { GapKey, GapValues } from "./GapValues";
import { PlanSweep, SweepKey } from "./PlanSweep";
import type { ChartContent } from "./shared";
import { MapKey, TechnologyMap } from "./TechnologyMap";

type Draw = ComponentType<{ content: ChartContent }>;
const CHARTS: Record<string, [Draw, Draw]> = {
  frontier_plot: [FrontierPlot, FrontierKey],
  cost_bridge: [CostBridge, BridgeKey],
  gap_values: [GapValues, GapKey],
  capability_heatmap: [CapabilityHeatmap, HeatmapKey],
  technology_map: [TechnologyMap, MapKey],
  plan_sweep: [PlanSweep, SweepKey],
};

interface Props {
  title: string;
  content: ChartContent;
  synthetic?: boolean;
  foot?: ReactNode;
}

/** The own drawing of a chart, or the general one when its name is new. */
export function ChartBlock({ title, content, synthetic, foot }: Props) {
  const [Drawing, Key] = CHARTS[content.chart ?? ""] ?? [Fallback, null];
  return (
    <ChartCard title={title} content={content} synthetic={synthetic} foot={foot} chartKey={Key && <Key content={content} />}>
      <Drawing content={content} />
    </ChartCard>
  );
}
