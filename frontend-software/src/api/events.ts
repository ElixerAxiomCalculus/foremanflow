import type { Transport } from "./transport";

export interface ReportBlock {
  id: string;
  created_at: string;
  synthetic: boolean;
  order: number;
  section: string;
  block_type: string;
  depth: "brief" | "full";
  title: string;
  content: Record<string, unknown>;
  claim_ids: string[];
}

interface Base {
  step: number;
  agent_id: string | null;
  created_at: string;
}
export type AgentStatus = "ok" | "partial" | "failed" | "needs_human";
export type RunEvent =
  | (Base & { kind: "run"; status: string; gate: "C1" | "C2" | "C3" | null })
  | (Base & { kind: "step"; status: "started" | "finished"; name?: string })
  | (Base & { kind: "agent"; status: AgentStatus })
  | (Base & { kind: "block"; status: "ready"; block: ReportBlock })
  | { kind: "end"; status: string };

export interface RawEvent {
  id: string;
  type: string;
  data: string;
}

/** Splits stream text into events; the unfinished rest is kept for the next piece. */
export function splitEvents(text: string): { events: RawEvent[]; rest: string } {
  const parts = text.replaceAll("\r\n", "\n").split("\n\n");
  const rest = parts.pop() ?? "";
  const events: RawEvent[] = [];
  for (const part of parts) {
    const event: RawEvent = { type: "message", id: "", data: "" };
    for (const line of part.split("\n")) {
      if (line.startsWith("id: ")) event.id = line.slice(4);
      else if (line.startsWith("event: ")) event.type = line.slice(7);
      else if (line.startsWith("data: ")) event.data += line.slice(6);
    }
    if (event.data) events.push(event);
  }
  return { events, rest };
}

export class StreamError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

export function parseEvent(raw: RawEvent): RunEvent {
  return { ...JSON.parse(raw.data), kind: raw.type } as RunEvent;
}

interface Options {
  send: Transport["send"];
  runId: string;
  onEvent: (event: RunEvent) => void;
  onLink?: (connected: boolean) => void;
  signal?: AbortSignal;
  wait?: number;
}

/** Reads the events of one run until "end". Reconnects after a break and passes each event once. */
export async function readEvents({ send, runId, onEvent, onLink, signal, wait = 1000 }: Options) {
  let lastId = 0;
  while (!signal?.aborted) {
    try {
      const headers: Record<string, string> = { Accept: "text/event-stream" };
      if (lastId) headers["Last-Event-ID"] = String(lastId);
      const reply = await send(`/runs/${encodeURIComponent(runId)}/events`, {
        headers,
        signal,
        cache: "no-store",
      });
      if (!reply.ok || !reply.body) {
        const body = await reply.json().catch(() => ({}));
        throw new StreamError(reply.status, body.code ?? "http_error", body.message ?? reply.statusText);
      }
      onLink?.(true);
      const reader = reply.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        const { events, rest } = splitEvents(buffer + decoder.decode(value, { stream: true }));
        buffer = rest;
        for (const raw of events) {
          const id = Number(raw.id);
          if (id && id <= lastId) continue;
          if (id) lastId = id;
          onEvent(parseEvent(raw));
          if (raw.type === "end") return;
        }
      }
    } catch (error) {
      if (signal?.aborted) return;
      // An answer such as 401 or 404 does not get better by asking again.
      if (error instanceof StreamError) throw error;
    }
    onLink?.(false);
    await new Promise((wake) => setTimeout(wake, wait));
  }
}
