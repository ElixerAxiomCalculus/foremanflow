import { ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/Button";
import type { Claim } from "./model";

const WORDS = { high: "High certainty", medium: "Medium certainty", low: "Low certainty" };

/** One, two or three filled squares. */
export function Certainty({ level }: { level: Claim["certainty"] }) {
  const many = { low: 1, medium: 2, high: 3 }[level];
  return (
    <span className="inline-flex items-center gap-2 text-muted">
      <span className="inline-flex gap-0.5" aria-hidden>
        {[1, 2, 3].map((i) => (
          <span key={i} className={`size-2.5 border border-ink ${i <= many ? "bg-ink" : ""}`} />
        ))}
      </span>
      {WORDS[level] ?? level}
    </span>
  );
}

interface Props {
  name: string;
  claim?: Claim;
  onRecord: (id: string, path?: string) => void;
}

/** A claim with its figures; each figure leads to its record. */
export function ClaimSlip({ name, claim, onRecord }: Props) {
  if (!claim) return <p>Claim {name.slice(1)} is not in the evidence list of this report.</p>;
  const rest = claim.references.filter((r) => !claim.figures.some((f) => f.record_id === r));
  return (
    <article className="grid gap-4">
      <header>
        <p className="figures flex flex-wrap items-center justify-between gap-3 text-muted">
          Claim {claim.claim.slice(1)}
          <Certainty level={claim.certainty} />
        </p>
        <p className="mt-2 [overflow-wrap:anywhere]">{claim.text}</p>
      </header>
      {claim.quotes.map((q) => (
        <blockquote key={q} className="border-l-2 border-ink pl-4 [overflow-wrap:anywhere]">
          “{q}”
        </blockquote>
      ))}
      {claim.figures.length > 0 && (
        <ul aria-label="Figures of this claim">
          {claim.figures.map((f) => (
            <li key={f.slot} className="border-t">
              <button type="button" onClick={() => onRecord(f.record_id, f.path)} className="figures flex min-h-11 w-full items-center gap-3 text-left transition-colors duration-200 hover:text-muted">
                <span className="text-muted">{f.slot.replaceAll("_", " ")}</span>
                <span className="ml-auto [overflow-wrap:anywhere]">{f.value}</span>
                <ChevronRight size={17} strokeWidth={1.5} aria-hidden />
                <span className="sr-only">, open the source</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {rest.length > 0 && (
        <p className="flex flex-wrap items-center gap-x-1 border-t pt-2">
          <span className="text-muted">Also rests on</span>
          {rest.map((r, i) => (
            <Button key={r} look="plain" fit="tight" className="figures underline underline-offset-4" onClick={() => onRecord(r)}>
              record {i + 1}
            </Button>
          ))}
        </p>
      )}
    </article>
  );
}
