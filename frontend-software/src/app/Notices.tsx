import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { runs } from "@/api/queries";
import { call, useDesk } from "./desk";

const MOVING = ["queued", "running", "resuming"];
const ENDS: Record<string, [string, string]> = {
  finished: ["The report is ready", "Your run has finished."],
  failed: ["A run stopped", "It ended with an error."],
};

/** Tells Windows about approvals and finished runs. It looks only while a run is moving. */
export function Notices() {
  const on = useDesk((s) => s.prefs?.notify ?? false);
  const { data } = useQuery({
    ...runs(),
    enabled: on,
    refetchInterval: (q) => (q.state.data?.runs.some((r) => MOVING.includes(r.status)) ? 4000 : false),
    refetchIntervalInBackground: true,
  });
  const seen = useRef<Record<string, string> | null>(null);
  useEffect(() => {
    if (!data) return;
    const now = Object.fromEntries(data.runs.map((r) => [r.run_id, `${r.status}${r.pending_gate ?? ""}`]));
    for (const r of data.runs) {
      const old = seen.current?.[r.run_id];
      if (!old || old === now[r.run_id]) continue;
      const [title, body] = r.status === "waiting" ? ["A decision is needed", `Approval ${r.pending_gate} waits for you.`] : (ENDS[r.status] ?? []);
      if (title) void call("notify", { title, body });
    }
    seen.current = now;
  }, [data]);
  return null;
}
