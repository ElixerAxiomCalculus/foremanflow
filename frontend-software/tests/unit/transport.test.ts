import { afterEach, expect, test, vi } from "vitest";
import { api, ask, Fault } from "@/api/client";
import { live } from "@/api/live";
import { useSession } from "@/api/session";
import { setTransport } from "@/api/transport";

afterEach(() => {
  vi.unstubAllGlobals();
  useSession.getState().connect("http://127.0.0.1:8000", "");
});

test("the live transport uses the address and token of this moment", async () => {
  const seen: [string, Headers][] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    seen.push([url, init.headers as Headers]);
    return Response.json({ runs: [], total: 0 });
  });
  setTransport(live);
  useSession.getState().connect("http://127.0.0.1:9911", "invented");
  await ask(api.GET("/runs", { params: { query: { limit: 1 } } }));
  expect(seen[0][0]).toBe("http://127.0.0.1:9911/runs?limit=1");
  expect(seen[0][1].get("Authorization")).toBe("Bearer invented");
});

test("a body reaches the transport whole, and no answer becomes an offline fault", async () => {
  let body: unknown;
  setTransport({
    mode: "recorded",
    send: async (path, init) => {
      body = init?.body;
      if (path === "/health") throw new TypeError("no network");
      return Response.json({ run_id: "r", status: "queued" });
    },
  });
  await ask(api.POST("/runs", { body: { company_id: "a", depth: "full", seed: 7, offline: true } }));
  expect(JSON.parse(String(body))).toMatchObject({ company_id: "a", seed: 7 });
  await expect(ask(api.GET("/health"))).rejects.toMatchObject({ code: "offline" } satisfies Partial<Fault>);
});
