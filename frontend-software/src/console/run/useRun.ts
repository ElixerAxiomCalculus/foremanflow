import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Fault } from "@/api/client";
import { readEvents, type ReportBlock, type RunEvent, StreamError } from "@/api/events";
import { run as runQuery } from "@/api/queries";
import { useSession } from "@/api/session";
import { transport } from "@/api/transport";
import { advance, emptyProgress } from "../progress";
import { isOver } from "../words";
import type { Pending } from "./gates";

const NONE: RunEvent[] = [];

/** Report blocks of a run, each once and in order. */
export function blocksOf(events: RunEvent[]): ReportBlock[] {
  const all = events.flatMap((e) => (e.kind === "block" ? [e.block] : []));
  return [...new Map(all.map((b) => [b.id, b])).values()].sort((a, b) => a.order - b.order);
}

/** One run: its events as they come, and what the service says about its state. */
export function useRun(runId: string) {
  const token = useSession((s) => s.token);
  const store = useQueryClient();
  const [again, setAgain] = useState(0);
  const [stream, setStream] = useState<{ events: RunEvent[]; linked: boolean; fault: Fault | null }>({ events: NONE, linked: true, fault: null });

  useEffect(() => {
    const stop = new AbortController();
    const all: RunEvent[] = [];
    let timer = 0;
    // A reload sends all events at once, so they are drawn in groups.
    const show = () => {
      timer ||= window.setTimeout(() => {
        timer = 0;
        setStream((s) => ({ ...s, events: [...all] }));
      }, 40);
    };
    readEvents({
      send: transport().send,
      runId,
      signal: stop.signal,
      onLink: (linked) => setStream((s) => ({ ...s, linked, fault: null })),
      onEvent: (event) => {
        all.push(event);
        show();
        if (event.kind === "run" || event.kind === "end") {
          void store.invalidateQueries({ queryKey: ["run", runId] });
          void store.invalidateQueries({ queryKey: ["runs"] });
        }
      },
    }).catch((error) => {
      const fault = error instanceof StreamError ? new Fault(error.code, error.message, error.status) : new Fault("unknown", String(error));
      setStream((s) => ({ ...s, fault }));
    });
    return () => {
      stop.abort();
      clearTimeout(timer);
    };
  }, [runId, token, again, store]);

  const progress = useMemo(() => stream.events.reduce(advance, emptyProgress), [stream.events]);
  const state = useQuery({
    ...runQuery(runId),
    // An event can come a moment before the gate can be read.
    refetchInterval: (q) => (progress.gate && !q.state.data?.pending_approval && !isOver(q.state.data?.status ?? "") ? 1000 : false),
  });
  const pending = (state.data?.pending_approval ?? null) as unknown as Pending | null;
  return {
    ...stream,
    progress,
    state,
    pending,
    over: isOver(progress.status) || isOver(state.data?.status ?? ""),
    status: isOver(progress.status) ? progress.status : (state.data?.status ?? progress.status),
    retry: () => {
      setStream((s) => ({ ...s, fault: null }));
      setAgain((n) => n + 1);
      void state.refetch();
    },
  };
}
export type Run = ReturnType<typeof useRun>;
