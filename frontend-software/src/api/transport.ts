/** Carries every request of the console; the console does not know where the answers come from. */
export interface Transport {
  mode: "live" | "recorded";
  /** Answers like `fetch`, also for the event stream. */
  send: (path: string, init?: RequestInit) => Promise<Response>;
}

let current: Transport | undefined;

export function setTransport(transport: Transport) {
  current = transport;
}

export function transport(): Transport {
  if (!current) throw new Error("No transport is set");
  return current;
}
