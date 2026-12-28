import { createContext, type ReactNode, useContext, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Sheet } from "@/components/ui/Layer";
import { ClaimSlip } from "../report/ClaimSlip";
import type { Claim } from "../report/model";
import { Source } from "./Source";

type Page = { kind: "record"; id: string; path?: string } | { kind: "claims"; keys: string[] } | { kind: "list"; title: string; ids: string[] };
interface Openers {
  record: (id: string, path?: string) => void;
  claims: (keys: string[]) => void;
  list: (title: string, ids: string[]) => void;
}
const Open = createContext<Openers>({ record: () => {}, claims: () => {}, list: () => {} });
export const useSource = () => useContext(Open);

/** One sheet for all sources of a page; it can follow a figure back step by step. */
export function SourceSheet({ claims, children }: { claims: Record<string, Claim>; children: ReactNode }) {
  const [trail, setTrail] = useState<Page[]>([]);
  const [open, setOpen] = useState(false);
  const begin = (page: Page) => {
    setTrail([page]);
    setOpen(true);
  };
  const go = (page: Page) => setTrail([...trail, page]);
  const last = trail.at(-1);
  const onBack = trail.length > 1 ? () => setTrail(trail.slice(0, -1)) : undefined;
  return (
    <Open
      value={{
        record: (id, path) => begin({ kind: "record", id, path }),
        claims: (keys) => begin({ kind: "claims", keys }),
        list: (title, ids) => begin(ids.length === 1 ? { kind: "record", id: ids[0] } : { kind: "list", title, ids }),
      }}
    >
      {children}
      <Sheet open={open} onOpenChange={setOpen} title="Where this comes from">
        {last?.kind === "record" && <Source key={`${last.id}${last.path}`} id={last.id} path={last.path} onOpen={(id) => go({ kind: "record", id })} onBack={onBack} />}
        {last?.kind === "claims" && (
          <div className="grid gap-8">
            {last.keys.map((k) => (
              <ClaimSlip key={k} name={k} claim={claims[k]} onRecord={(id, path) => go({ kind: "record", id, path })} />
            ))}
          </div>
        )}
        {last?.kind === "list" && (
          <>
            <p>{last.title}</p>
            <p className="text-muted">This is computed from {last.ids.length} stored results.</p>
            <ul className="mt-3 grid gap-1">
              {last.ids.map((id, i) => (
                <li key={id}>
                  <Button look="plain" fit="tight" className="figures -ml-2.5 underline underline-offset-4" onClick={() => go({ kind: "record", id })}>
                    Result {i + 1}
                  </Button>
                </li>
              ))}
            </ul>
          </>
        )}
      </Sheet>
    </Open>
  );
}
