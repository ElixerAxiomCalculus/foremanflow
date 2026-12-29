import { queryOptions, useQuery } from "@tanstack/react-query";
import { api, ask, type Schemas } from "./client";
import type { ReportBlock } from "./events";

export const health = queryOptions({
  queryKey: ["health"],
  queryFn: () => ask(api.GET("/health")),
  refetchInterval: 15_000,
});
export const agents = queryOptions({ queryKey: ["agents"], queryFn: () => ask(api.GET("/agents")), staleTime: Infinity });
export const intakeForm = queryOptions({ queryKey: ["form"], queryFn: () => ask(api.GET("/intake/form")), staleTime: Infinity });

export const companies = queryOptions({
  queryKey: ["companies"],
  queryFn: () => ask(api.GET("/companies", { params: { query: { limit: 200 } } })),
});
export const company = (id: string) =>
  queryOptions({
    queryKey: ["companies", id],
    queryFn: () => ask(api.GET("/companies/{company_id}", { params: { path: { company_id: id } } })),
    enabled: !!id,
  });

export const runs = (limit = 50) =>
  queryOptions({ queryKey: ["runs", limit], queryFn: () => ask(api.GET("/runs", { params: { query: { limit } } })) });
export const run = (id: string) =>
  queryOptions({
    queryKey: ["run", id],
    queryFn: () => ask(api.GET("/runs/{run_id}", { params: { path: { run_id: id } } })),
  });

export const imports = (companyId?: string) =>
  queryOptions({
    queryKey: ["imports", companyId ?? ""],
    queryFn: () => ask(api.GET("/imports", { params: { query: { limit: 200, ...(companyId ? { company_id: companyId } : {}) } } })),
  });

export const peerGroups = queryOptions({ queryKey: ["groups"], queryFn: () => ask(api.GET("/peer-groups")) });

export type Answer = Schemas["AnswerView"];
export interface Report {
  synthetic: boolean;
  snapshot_id: string | null;
  seed: number;
  blocks: ReportBlock[];
  answer?: Answer | null;
}
export const report = (id: string) =>
  queryOptions({
    queryKey: ["report", id],
    queryFn: async () =>
      (await ask(api.GET("/runs/{run_id}/report", { params: { path: { run_id: id } } }))) as unknown as Report,
    staleTime: Infinity,
  });

export const evidence = (id: string) =>
  queryOptions({
    queryKey: ["evidence", id],
    queryFn: () => ask(api.GET("/evidence/{record_id}", { params: { path: { record_id: id } } })),
    staleTime: Infinity,
  });

export const reviews = (companyId: string, status: "open" | "all") =>
  queryOptions({
    queryKey: ["reviews", companyId, status],
    queryFn: () => ask(api.GET("/reviews", { params: { query: { company_id: companyId, status } } })),
    enabled: !!companyId,
  });

/** Names of the agents by their number. */
export function useNames(): Record<string, string> {
  const { data } = useQuery({ ...agents, select: (d) => Object.fromEntries(d.agents.map((a) => [a.id, a.name])) });
  return data ?? {};
}
