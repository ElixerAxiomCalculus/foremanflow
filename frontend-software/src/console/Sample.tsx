import { motion } from "motion/react";
import { Tabs } from "radix-ui";
import { useEffect, useMemo, useState } from "react";
import { Group, Panel, Separator } from "react-resizable-panels";
import { parseEvent, type ReportBlock, splitEvents } from "@/api/events";
import { useStill } from "@/app/hooks";
import { ChartCard } from "@/charts/ChartCard";
import { FrontierKey, FrontierPlot } from "@/charts/FrontierPlot";
import type { ChartContent } from "@/charts/shared";
import { Bearing } from "@/components/bearing/Bearing";
import { Button } from "@/components/ui/Button";
import recording from "../../tests/fixtures/events.txt?raw";
import saved from "../../tests/fixtures/run.json";
import { advance, emptyProgress } from "./progress";
import { ProgressTree } from "./ProgressTree";
import { Tape } from "./Tape";

const events = splitEvents(recording).events.map(parseEvent);
const names = Object.fromEntries(saved.agents.agents.map((a) => [a.id, a.name]));
const timeOf = (i: number): number => {
  const e = events[i];
  return e.kind === "end" ? timeOf(i - 1) : Date.parse(e.created_at);
};

/** The design sample: a recorded synthetic run, replayed at the speed it had. */
export default function Sample() {
  const start = Number(new URLSearchParams(location.search).get("at")) || 0;
  const [seen, setSeen] = useState(start || 1);
  const still = useStill();
  const [plays, setPlays] = useState(start ? 0 : 1);
  useEffect(() => {
    if (!plays) return;
    const begun = Date.now();
    const beat = setInterval(() => {
      const now = timeOf(0) + Date.now() - begun;
      const next = events.findIndex((_, i) => timeOf(i) > now);
      setSeen(next < 0 ? events.length : next);
      if (next < 0) clearInterval(beat);
    }, 60);
    return () => clearInterval(beat);
  }, [plays]);

  const progress = useMemo(() => events.slice(0, seen).reduce(advance, emptyProgress), [seen]);
  const blocks = events.slice(0, seen).flatMap((e): ReportBlock[] => (e.kind === "block" ? [e.block] : []));
  const label = blocks.find((b) => b.content.role === "label");
  const plot = blocks.find((b) => b.content.chart === "frontier_plot");
  const speed = progress.gate ? 0 : progress.status === "finished" ? 0.3 : 1.5;
  const [phone] = useState(() => matchMedia("(max-width: 767px)").matches);

  const chat = (
    <div className="h-full overflow-y-auto px-5 py-6 md:px-8">
      <div className="mx-auto max-w-[520px]">
        <div className="mb-6 flex items-center gap-4">
          <Bearing className="size-[88px] shrink-0" speed={speed} />
          <div>
            <h1 className="text-xl">Recorded synthetic run</h1>
            <p className="text-muted">Replayed at its real speed. Its three approvals were given by a script.</p>
          </div>
        </div>
        <ProgressTree progress={progress} names={names} />
        <div className="mt-2 flex gap-2.5">
          <Button onClick={() => setPlays(plays + 1)}>Play again</Button>
          <Button
            look="plain"
            onClick={() => {
              setPlays(0);
              setSeen(events.length);
            }}
          >
            Go to the end
          </Button>
        </div>
      </div>
    </div>
  );
  const paper = (
    <motion.div
      className="h-full overflow-y-auto md:border-l"
      initial={still ? { opacity: 0 } : { x: "100%" }}
      animate={still ? { opacity: 1 } : { x: 0 }}
      transition={{ duration: still ? 0.15 : 0.6, ease: [0.3, 0, 0.1, 1] }}
    >
      <div className="mx-auto grid max-w-[940px] gap-5 px-5 py-6 md:px-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-2xl">{label?.title ?? "Report"}</h2>
          <span className="-rotate-2 rounded-md border-2 border-ink px-3 py-1">Synthetic data</span>
        </div>
        <p className="text-muted">{label ? String(label.content.text) : "The report is drawn here after the last approval."}</p>
        {!plot && <Tape events={events.slice(0, seen)} />}
        {plot && (
          <ChartCard title={plot.title} content={plot.content as unknown as ChartContent} chartKey={<FrontierKey />}>
            <FrontierPlot content={plot.content as unknown as ChartContent} />
          </ChartCard>
        )}
      </div>
    </motion.div>
  );
  if (phone)
    return (
      <main className="flex min-h-0 flex-1 flex-col">
        <Tabs.Root defaultValue="chat" className="flex min-h-0 flex-1 flex-col">
          <Tabs.List className="flex shrink-0 border-b px-5" aria-label="View">
            {["chat", "dashboard"].map((t) => (
              <Tabs.Trigger
                key={t}
                value={t}
                className="-mb-px min-h-12 flex-1 border-b-2 border-transparent text-muted capitalize data-[state=active]:border-ink data-[state=active]:text-ink"
              >
                {t}
              </Tabs.Trigger>
            ))}
          </Tabs.List>
          <Tabs.Content value="chat" className="min-h-0 flex-1">
            {chat}
          </Tabs.Content>
          <Tabs.Content value="dashboard" className="min-h-0 flex-1 overflow-hidden">
            {paper}
          </Tabs.Content>
        </Tabs.Root>
      </main>
    );
  return (
    <main className="min-w-0 flex-1 overflow-hidden">
      <Group className="h-full">
        <Panel defaultSize="36%" minSize="320px">
          {chat}
        </Panel>
        <Separator className="w-1.5 bg-transparent transition-colors duration-200 hover:bg-line focus-visible:bg-ink" aria-label="Width of the chat" />
        <Panel minSize="380px">{paper}</Panel>
      </Group>
    </main>
  );
}
