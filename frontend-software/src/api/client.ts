import createClient from "openapi-fetch";
import type { components, paths } from "./schema";
import { transport } from "./transport";

export type Schemas = components["schemas"];
export interface Problem {
  field?: string;
  problem: string;
}

/** Brings the shapes that `details` can have to one list. */
export function problemsOf(details: unknown): Problem[] {
  if (Array.isArray(details)) return details.filter((d) => d && typeof d.problem === "string");
  if (details && typeof details === "object") {
    const { findings, fields } = details as { findings?: unknown; fields?: unknown };
    if (Array.isArray(findings)) return problemsOf(findings);
    if (Array.isArray(fields)) return fields.map((f) => ({ field: String(f), problem: "is not known" }));
  }
  return [];
}

/** An error answer of the service, or no answer at all. */
export class Fault extends Error {
  problems: Problem[];
  constructor(
    readonly code: string,
    message: string,
    readonly status = 0,
    readonly details: unknown = null,
    readonly requestId = "",
  ) {
    super(message);
    this.problems = problemsOf(details);
  }
}

// Only the path is used; the transport knows the address.
const ORIGIN = "http://service";
export const api = createClient<paths>({
  baseUrl: ORIGIN,
  fetch: async (request) =>
    transport().send(request.url.slice(ORIGIN.length), {
      method: request.method,
      headers: request.headers,
      body: request.method === "GET" ? undefined : await request.text(),
      signal: request.signal,
    }),
});
api.use({
  // fetch throws the same error for a stopped service and for a refused origin.
  onError: ({ error }) => (error instanceof TypeError ? new Fault("offline", "No connection to the service") : undefined),
});

const faultOf = (body: unknown, status: number) => {
  const b = (body ?? {}) as { code?: string; message?: string; details?: unknown; request_id?: string };
  return new Fault(b.code ?? "http_error", b.message ?? `The service answered with ${status}`, status, b.details, b.request_id);
};

/** The data of an answer; an error answer is thrown. */
export async function ask<T>(call: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  const { data, error, response } = await call;
  if (!response.ok || data === undefined) throw faultOf(error, response.status);
  return data;
}

async function plain(path: string, options: RequestInit = {}): Promise<Response> {
  const reply = await transport().send(path, options).catch(() => {
    throw new Fault("offline", "No connection to the service");
  });
  if (!reply.ok) throw faultOf(await reply.json().catch(() => null), reply.status);
  return reply;
}

export async function sendFile(file: File, fields: Record<string, string | undefined>): Promise<Schemas["ImportSaved"]> {
  const form = new FormData();
  form.append("file", file);
  for (const [key, value] of Object.entries(fields)) if (value) form.append(key, value);
  return (await plain("/imports", { method: "POST", body: form })).json();
}

/** Loads an export with the token and hands it to the browser as a file. */
export async function saveReport(runId: string, format: "pdf" | "html", depth: "brief" | "full") {
  const reply = await plain(`/runs/${encodeURIComponent(runId)}/report?format=${format}&depth=${depth}`);
  saveBlob(await reply.blob(), `report-${depth}.${format}`);
}

export function saveBlob(blob: Blob, name: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}
