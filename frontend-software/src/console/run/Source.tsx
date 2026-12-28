import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { evidence } from "@/api/queries";
import { Button } from "@/components/ui/Button";
import { Loading, Stamp, Trouble } from "@/components/ui/States";

const TIERS: Record<number, string> = { 1: "Structured data", 2: "Document", 3: "Open web" };
const textOf = (v: unknown): string | null => (typeof v === "string" || typeof v === "number" || typeof v === "boolean" ? String(v) : null);
const HIDDEN = new Set(["id", "created_at", "company_id", "run_id", "supersedes", "synthetic", "references", "quote"]);

const at = (record: unknown, path: string) => path.split("/").reduce<unknown>((v, key) => (v && typeof v === "object" ? (v as Record<string, unknown>)[key] : undefined), record);

/** One stored record: where it comes from, the words of the source, and what it was computed from. */
interface Props {
  id: string;
  path?: string;
  onOpen: (id: string) => void;
  onBack?: () => void;
}

export function Source({ id, path, onOpen, onBack }: Props) {
  const { data, error, refetch } = useQuery(evidence(id));
  const back = onBack && (
    <Button look="plain" fit="tight" className="-ml-2.5 justify-self-start" onClick={onBack}>
      <ArrowLeft size={17} strokeWidth={1.5} aria-hidden />
      Back
    </Button>
  );
  if (error)
    return (
      <div className="grid gap-4">
        {back}
        <Trouble error={error} onRetry={() => void refetch()} />
      </div>
    );
  if (!data) return <Loading>Looking up the source</Loading>;
  const record = data.record as Record<string, unknown>;
  const further = Array.isArray(record.references) ? record.references.filter((r): r is string => typeof r === "string") : [];
  const stored = path ? textOf(at(record, path)) : null;
  const facts = Object.entries(record).flatMap(([key, value]) => {
    const text = HIDDEN.has(key) ? null : textOf(value);
    return text ? [[key.replaceAll("_", " "), text]] : [];
  });
  return (
    <div className="grid gap-5">
      {back}
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-muted">Source</p>
          <p className="[overflow-wrap:anywhere]">{data.source}</p>
          <p className="text-muted">{[data.page, data.tier ? TIERS[data.tier] : null].filter(Boolean).join(", ")}</p>
        </div>
        {data.synthetic && <Stamp />}
      </div>
      {data.quote && (
        <blockquote className="border-l-2 border-ink pl-4">
          <p className="figures [overflow-wrap:anywhere]">“{data.quote}”</p>
        </blockquote>
      )}
      {stored && (
        <p className="border-l-2 border-ink pl-4">
          <span className="block text-muted">Stored value</span>
          <span className="figures [overflow-wrap:anywhere]">{stored}</span>
        </p>
      )}
      {facts.length > 0 && (
        <dl className="figures grid grid-cols-[auto_1fr] gap-x-5 gap-y-1.5 border-t pt-4 text-[15px]">
          {facts.map(([key, value]) => (
            <div key={key} className="contents">
              <dt className="text-muted first-letter:uppercase">{key}</dt>
              <dd className="[overflow-wrap:anywhere]">{value}</dd>
            </div>
          ))}
        </dl>
      )}
      {further.length > 0 && (
        <div className="border-t pt-4">
          <p className="mb-2 text-muted">Computed from</p>
          <ul className="grid gap-1">
            {further.map((r, i) => (
              <li key={r}>
                <Button look="plain" fit="tight" className="figures -ml-2.5 underline underline-offset-4" onClick={() => onOpen(r)}>
                  Record {i + 1} of {further.length}
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
