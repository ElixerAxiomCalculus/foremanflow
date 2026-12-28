const format = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" });
export const day = (iso: string) => format.format(new Date(iso));

export const RUN_STATUS: Record<string, string> = {
  queued: "In the queue",
  running: "Running",
  resuming: "Running",
  waiting: "Waits for you",
  finished: "Finished",
  rejected: "Rejected",
  cancelled: "Stopped",
  failed: "Failed",
};
export const SECTIONS: Record<string, string> = {
  position: "Position",
  peers: "Peers",
  gaps: "Cost gaps",
  technology: "Technology",
  market: "Market",
  potential: "Potential",
  confidence: "Confidence",
  evidence: "Evidence",
};
export const isOver = (status: string) => ["finished", "rejected", "cancelled", "failed"].includes(status);
