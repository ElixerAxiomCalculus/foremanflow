import { ChartScatter, Download, Table2 } from "lucide-react";
import { type ReactNode, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Pop } from "@/components/ui/Layer";
import { DataTable } from "./DataTable";
import { saveChart } from "./save";
import type { ChartContent } from "./shared";

interface Props {
  title: string;
  content: ChartContent;
  chartKey?: ReactNode;
  synthetic?: boolean;
  foot?: ReactNode;
  children: ReactNode;
}

/** Frame of every chart: title, key, and the same data as a table. */
export function ChartCard({ title, content, chartKey, synthetic = false, foot, children }: Props) {
  const figure = useRef<HTMLElement>(null);
  const [fault, setFault] = useState("");
  const save = (kind: "svg" | "png") => {
    setFault("");
    saveChart(figure.current!, title, synthetic, kind).catch((e) => setFault(e instanceof Error ? e.message : "The file could not be made"));
  };
  const [table, setTable] = useState(false);
  return (
    <figure ref={figure} className="rounded-card border bg-surface p-5 md:p-7">
      <figcaption className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <h3 className="text-xl">{title}</h3>
        <div className="-my-2 -mr-2 flex flex-wrap">
        <Button look="plain" fit="tight" onClick={() => setTable(!table)}>
          {table ? <ChartScatter size={17} strokeWidth={1.5} aria-hidden /> : <Table2 size={17} strokeWidth={1.5} aria-hidden />}
          {table ? "Show the drawing" : "Show the table"}
        </Button>
        {!table && (
          <Pop
            trigger={
              <Button look="plain" fit="icon" aria-label={`Save the drawing: ${title}`}>
                <Download size={17} strokeWidth={1.5} aria-hidden />
              </Button>
            }
          >
            <p>Save this drawing</p>
            <div className="mt-3 flex gap-2.5">
              <Button onClick={() => save("png")}>PNG picture</Button>
              <Button onClick={() => save("svg")}>SVG drawing</Button>
            </div>
            {fault && <p role="alert" className="mt-3">Error: {fault}</p>}
          </Pop>
        )}
        </div>
        {!table && <div className="basis-full">{chartKey}</div>}
      </figcaption>
      {table ? (
        <DataTable rows={content.rows} label={`${title}, table`} />
      ) : (
        children
      )}
      {foot}
    </figure>
  );
}
