import { CircleAlert, Download, FilePlus } from "lucide-react";
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { saveReport } from "@/api/client";
import type { ReportBlock } from "@/api/events";
import { transport } from "@/api/transport";
import { ChartBlock } from "@/charts/ChartBlock";
import { DataTable } from "@/charts/DataTable";
import type { ChartContent } from "@/charts/shared";
import { Button } from "@/components/ui/Button";
import { Choice } from "@/components/ui/Field";
import { Pop } from "@/components/ui/Layer";
import { Stamp, Trouble } from "@/components/ui/States";
import { FieldLinks } from "../intake/FieldLinks";
import { useSource } from "../run/SourceSheet";
import { SECTIONS } from "../words";
import { Certainty } from "./ClaimSlip";
import { Metric } from "./Metric";
import { claimsOf, FILLS, isLabel, placeOf, PLAIN_NOTE, type Section, sectionsOf, sentencesOf } from "./model";
import { Focus, Sentences } from "./Sentences";

const card = "rounded-card border bg-surface p-5 md:p-7";
type Depth = "brief" | "full";

function SourceButton({ block }: { block: ReportBlock }) {
  const source = useSource();
  const refs = (block.content.references ?? []) as string[];
  if (!refs.length) return null;
  return (
    <Button look="plain" fit="tight" className="mt-3 -mb-2 -ml-2.5 underline underline-offset-4" onClick={() => source.list(block.title, refs)}>
      Open the source
    </Button>
  );
}

/** What a reader must know about a table or drawing, in one or two sentences. */
const NoteLine = ({ block }: { block: ReportBlock }) => (block.content.note ? <p className="mt-4 text-muted">{String(block.content.note)}</p> : null);

function Block({ block }: { block: ReportBlock }) {
  const { content, title } = block;
  if (block.block_type === "metric") return <Metric block={block} />;
  if (block.block_type === "chart")
    return <ChartBlock title={title} content={content as unknown as ChartContent} synthetic={block.synthetic} foot={<><NoteLine block={block} /><SourceButton block={block} /></>} />;
  if (Array.isArray(content.rows))
    return (
      <section className={card} aria-label={title}>
        <h3 className="mb-4 text-xl">{title}</h3>
        <DataTable rows={content.rows as Record<string, unknown>[]} label={`${title}, table`} own="Company" />
        <NoteLine block={block} />
        <SourceButton block={block} />
      </section>
    );
  return (
    <div className="max-w-[68ch] text-lg">
      <p>
        <Sentences id={block.id} sentences={sentencesOf(block)} />
      </p>
    </div>
  );
}

function Notes({ part, notes, focus, companyId }: { part: string; notes: ReportBlock[]; focus?: string; companyId?: string }) {
  const [open, setOpen] = useState(false);
  const wanted = notes.findIndex((n) => focus?.startsWith(`${n.id}:`)) > 2;
  const shown = open || wanted ? notes : notes.slice(0, 3);
  return (
    <section className={card} aria-label={`Notes: ${part}`}>
      <h3 className="figures text-xl">Notes ({notes.length})</h3>
      <ul className="mt-3">
        {shown.map((n) => (
          <li key={n.id} className="flex gap-3 border-t py-3">
            <CircleAlert size={18} strokeWidth={1.5} className="mt-1 shrink-0" aria-hidden />
            <div>
              <p>
                {n.title !== PLAIN_NOTE && `${n.title}: `}
                <Sentences id={n.id} sentences={sentencesOf(n)} />
              </p>
              {companyId && transport().mode === "live" && <FieldLinks companyId={companyId} ids={(n.content.fields ?? []) as string[]} />}
            </div>
          </li>
        ))}
      </ul>
      {notes.length > 3 && !wanted && (
        <Button look="plain" fit="tight" className="-ml-2.5" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Show the first three" : `Show all ${notes.length}`}
        </Button>
      )}
    </section>
  );
}

function Missing({ section, block }: { section: string; block: ReportBlock }) {
  // No file can fill a part that does not cover the industry.
  const fillable = block.content.fillable !== false;
  return (
    <div className="rounded-card border border-dashed border-muted p-5 md:p-7">
      <p>{String(block.content.text)}</p>
      {fillable && FILLS[section] && <p className="mt-1 text-muted">{FILLS[section]} would fill this part in a new run.</p>}
      {fillable && (
        <Button asChild className="mt-4">
          <Link to="/console/files">
            <FilePlus size={17} strokeWidth={1.5} aria-hidden />
            Add a file
          </Link>
        </Button>
      )}
    </div>
  );
}

function Evidence({ block }: { block: ReportBlock }) {
  const source = useSource();
  const [open, setOpen] = useState(false);
  const claims = claimsOf([block]);
  return (
    <section className={card} aria-label="All claims">
      <p className="figures text-muted">{claims.length} claims carry this report. Open one to see its figures and sources.</p>
      <ul className="mt-3">
        {(open ? claims : claims.slice(0, 5)).map((c) => (
          <li key={c.claim} className="border-t">
            <button type="button" onClick={() => source.claims([c.claim])} className="figures grid w-full grid-cols-[36px_1fr] gap-x-2 py-3 text-left transition-colors duration-200 hover:text-muted">
              <span className="text-muted">{c.claim.slice(1)}</span>
              <span className="[overflow-wrap:anywhere]">
                {c.text}
                <span className="mt-1 block">
                  <Certainty level={c.certainty} />
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      {claims.length > 5 && (
        <Button look="plain" fit="tight" className="-ml-2.5" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Show the first five" : `Show all ${claims.length}`}
        </Button>
      )}
    </section>
  );
}

/** Width of each card on the board: a figure stands beside its drawing. */
function span(block: ReportBlock, all: ReportBlock[]): string {
  const metric = all.some((b) => b.block_type === "metric");
  const first = all.find((b) => b.block_type === "chart");
  if (block.block_type === "metric" && first) return "@3xl:col-span-4";
  if (metric && block === first) return "@3xl:col-span-8";
  return "@3xl:col-span-12";
}
/** The metric comes before the drawing that it stands beside. */
const rank = (b: ReportBlock) => (b.block_type === "text" ? 0 : b.block_type === "metric" ? 1 : b.block_type === "chart" ? 2 : 3);

function Part({ section, focus, companyId }: { section: Section; focus?: string; companyId?: string }) {
  const lead = section.id === "position";
  // The first section leads with score, range and main drawing.
  const blocks = [...section.blocks].sort((a, b) => (lead ? (rank(a) || 9) - (rank(b) || 9) : rank(a) - rank(b)));
  return (
    <section id={`part-${section.id}`} aria-labelledby={`head-${section.id}`} className="scroll-mt-20">
      <h2 id={`head-${section.id}`} className="mb-4 border-t pt-4 text-3xl">
        {SECTIONS[section.id] ?? section.id}
      </h2>
      <div className="grid gap-5 @3xl:grid-cols-12">
        {section.missing && (
          <div className="@3xl:col-span-12">
            <Missing section={section.id} block={section.missing} />
          </div>
        )}
        {blocks.map((b) => (
          <div key={b.id} className={`plot-in min-w-0 ${span(b, blocks)}`}>
            {b.block_type === "evidence" ? <Evidence block={b} /> : <Block block={b} />}
          </div>
        ))}
        {section.notes.length > 0 && (
          <div className="@3xl:col-span-12">
            <Notes part={SECTIONS[section.id] ?? section.id} notes={section.notes} focus={focus} companyId={companyId} />
          </div>
        )}
      </div>
    </section>
  );
}

function Export({ runId, depth }: { runId: string; depth: Depth }) {
  const [state, setState] = useState<{ busy?: string; error?: unknown }>({});
  const save = (format: "pdf" | "html") => {
    setState({ busy: format });
    saveReport(runId, format, depth).then(
      () => setState({}),
      (error) => setState({ error }),
    );
  };
  return (
    <Pop
      trigger={
        <Button>
          <Download size={17} strokeWidth={1.5} aria-hidden />
          Export
        </Button>
      }
    >
      <p>Save the {depth} report</p>
      <div className="mt-3 flex gap-2.5">
        <Button disabled={!!state.busy} onClick={() => save("pdf")}>
          {state.busy === "pdf" ? "Making it" : "PDF"}
        </Button>
        <Button disabled={!!state.busy} onClick={() => save("html")}>
          {state.busy === "html" ? "Making it" : "HTML"}
        </Button>
      </div>
      {!!state.error && (
        <div className="mt-3">
          <Trouble error={state.error} />
        </div>
      )}
    </Pop>
  );
}

interface Props {
  runId: string;
  name: string;
  blocks: ReportBlock[];
  /** A claim that was clicked in the chat. */
  wanted: { claim: string; turn: number } | null;
  extra?: ReactNode;
  /** Shown before the last approval; it cannot be saved as a file. */
  draft?: boolean;
  companyId?: string;
}

export function Report({ runId, name, blocks, wanted, extra, draft, companyId }: Props) {
  const [chosen, setChosen] = useState<Depth>("full");
  const place = wanted ? placeOf(blocks, wanted.claim) : null;
  // The brief report grows when the pen has to reach the full one.
  const [seen, setSeen] = useState(0);
  const forced = !!place && place.depth === "full" && wanted!.turn > seen;
  const depth = forced ? "full" : chosen;
  const parts = useMemo(() => sectionsOf(blocks, depth), [blocks, depth]);
  const label = blocks.find(isLabel);
  const [here, setHere] = useState("");
  useEffect(() => {
    const watch = new IntersectionObserver((all) => all.forEach((e) => e.isIntersecting && setHere(e.target.id)), { rootMargin: "-15% 0px -75% 0px" });
    for (const p of parts) {
      const el = document.getElementById(`part-${p.id}`);
      if (el) watch.observe(el);
    }
    return () => watch.disconnect();
  }, [parts]);
  return (
    <Focus value={place && wanted ? { id: place.id, turn: wanted.turn } : null}>
      <article className="@container grid gap-6">
        <header className="grid gap-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <h2 className="text-3xl [overflow-wrap:anywhere]">{name}</h2>
            <div className="flex flex-wrap gap-3">
              {draft && <Stamp>Draft</Stamp>}
              {blocks.some((b) => b.synthetic) && <Stamp />}
            </div>
          </div>
          {label && <p className="border-l-2 border-ink pl-4">{String(label.content.text)}</p>}
          <div className="flex flex-wrap items-center gap-3">
            <Choice
              label="Length of the report"
              value={depth}
              options={[
                { value: "brief", label: "Brief" },
                { value: "full", label: "Full" },
              ]}
              onChange={(v) => {
                setSeen(wanted?.turn ?? 0);
                setChosen(v);
              }}
            />
            {!draft && <Export runId={runId} depth={depth} />}
            {extra}
          </div>
        </header>
        <nav aria-label="Sections" className="frost sticky top-0 z-20 -mx-5 flex gap-1 overflow-x-auto overflow-y-hidden border-b px-5 md:-mx-8 md:px-8">
          {parts.map((p) => (
            <a
              key={p.id}
              href={`#part-${p.id}`}
              aria-current={here === `part-${p.id}` ? "true" : undefined}
              onClick={(e) => {
                e.preventDefault();
                document.getElementById(`part-${p.id}`)?.scrollIntoView();
              }}
              className="-mb-px flex min-h-11 items-center border-b-2 border-transparent px-2.5 whitespace-nowrap text-muted transition-colors duration-200 hover:text-ink aria-[current=true]:border-ink aria-[current=true]:text-ink"
            >
              {SECTIONS[p.id] ?? p.id}
            </a>
          ))}
        </nav>
        <div className="grid gap-12 pb-16">
          {parts.map((p) => (
            <Part key={p.id} section={p} focus={place?.id} companyId={companyId} />
          ))}
        </div>
      </article>
    </Focus>
  );
}
