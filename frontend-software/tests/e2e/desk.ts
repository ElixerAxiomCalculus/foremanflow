import type { Page } from "@playwright/test";

/** Stands in for the Windows shell, so the guide and the settings can be tested in a browser. All of it is synthetic. */
export async function mockDesk(page: Page, given: { prefs?: Record<string, unknown>; service?: Record<string, unknown>; failOnce?: boolean; news?: Record<string, unknown>; about?: Record<string, unknown> } = {}) {
  await page.addInitScript((set) => {
    const kept = JSON.parse(sessionStorage.getItem("desk") ?? "null");
    const prefs = kept ?? { name: "", company: "", size: "basic", heavy_dir: null, setup_step: 1, setup_done: false, notify: false, contact_name: "", contact_email: "", auto_download: true, beta: false, skip_version: "", seen_version: "1.0.0", ...set.prefs };
    let service: Record<string, unknown> = set.service ?? { state: "off" };
    let setup = { running: false, parts: [] as Record<string, unknown>[], finished: false, size: "" };
    let failed = !set.failOnce;
    let news: Record<string, unknown> = { state: "none", version: "", size: 0, done: 0, releases: null, at_close: false, checked: 0, note: "", ...set.news };
    const heard: Record<string, number[]> = {};
    const calls: [string, unknown][] = [];
    const w = window as unknown as Record<string, unknown>;
    w.deskCalls = calls;
    const tell = (event: string, payload: unknown = null) => {
      for (const id of heard[event] ?? []) (w[`_${id}`] as (e: unknown) => void)({ event, id, payload });
    };
    const ready = () => {
      service = { state: "ready", address: "http://127.0.0.1:8123", token: "", restarts: 0 };
      tell("service");
    };
    const work = (size: string) => {
      if (setup.running) return;
      const ids = ["packages", ...(size === "basic" ? [] : ["models"]), ...(size === "qwen" ? ["qwen"] : [])];
      setup = { running: true, finished: false, size, parts: ids.map((id) => ({ id, step: "waiting", done: 0, total: 1_800_000_000, note: "" })) };
      setup.parts[0] = { ...setup.parts[0], step: "loading", done: 620_000_000 };
      tell("setup");
      setTimeout(() => {
        if (!failed) {
          failed = true;
          setup = { ...setup, running: false, parts: setup.parts.map((p, i) => (i ? p : { ...p, step: "failed", note: "The internet connection was lost. What is already here stays; go on when the connection is back." })) };
        } else if (size === "qwen") {
          setup = { ...setup, running: false, parts: setup.parts.map((p) => ({ ...p, step: p.id === "qwen" ? "needs_ollama" : "checked" })) };
        } else {
          setup = { ...setup, running: false, finished: true, parts: setup.parts.map((p) => ({ ...p, step: "checked" })) };
          prefs.size = size;
          ready();
        }
        tell("setup");
      }, 400);
    };
    const commands: Record<string, (a: never) => unknown> = {
      prefs: () => ({ ...prefs }),
      about: () => ({ version: "1.0.0", old: null, can_go_back: null, ...set.about }),
      update_state: () => news,
      update_at_close: ({ on }: { on: boolean }) => {
        news = { ...news, at_close: on };
        tell("update");
      },
      update_skip: () => {
        news = { ...news, state: "none" };
        tell("update");
        return { ...prefs, skip_version: "1.1.0" };
      },
      prefs_save: ({ changes }: { changes: Record<string, unknown> }) => {
        Object.assign(prefs, changes);
        sessionStorage.setItem("desk", JSON.stringify(prefs));
        return { ...prefs };
      },
      service: () => service,
      service_restart: ready,
      setup_state: () => ({ ...setup }),
      setup_start: ({ size }: { size: string }) => work(size),
      setup_pause: () => {
        setup = { ...setup, running: false };
        tell("setup");
      },
      computer: () => ({ windows: "Windows 11 25H2", windows_fits: true, memory_gb: 15.7, cores: 8, processor: "Synthetic processor", graphics: "Synthetic card", graphics_gb: 4, browser: "Edge", disk: "C:\\Synthetic\\ForemanFlowData", free_gb: 14, suggested: "full" }),
      ollama_state: () => "missing",
      data_info: () => ({ folder: "C:\\Synthetic\\ForemanFlowData\\user", user_bytes: 4e6, heavy_folder: "C:\\Synthetic\\ForemanFlowData", heavy_bytes: 9.2e9, last_backup: null }),
      data_export: () => "C:\\Synthetic\\data.zip",
      report_text: () => "ForemanFlow 1.0.0\r\nWindows 11",
      report_save: () => "C:\\Synthetic\\problem.txt",
      "plugin:event|listen": ({ event, handler }: { event: string; handler: number }) => ((heard[event] ??= []).push(handler), handler),
    } as never;
    let next = 1;
    w.__TAURI_EVENT_PLUGIN_INTERNALS__ = { unregisterListener: () => {} };
    w.__TAURI_INTERNALS__ = {
      transformCallback: (then: unknown) => ((w[`_${++next}`] = then), next),
      unregisterCallback: () => {},
      invoke: async (command: string, args: never) => {
        calls.push([command, args]);
        return commands[command]?.(args) ?? null;
      },
    };
  }, given);
}

export const deskCalls = (page: Page, name: string) => page.evaluate((n) => (window as unknown as { deskCalls: [string, unknown][] }).deskCalls.filter((c) => c[0] === n).map((c) => c[1]), name);

const ROWS = [
  ["sec_edgar", "SEC EDGAR", ["sec_contact_name", "sec_contact_email"]],
  ["openalex", "OpenAlex", ["openalex_api_key"]],
  ["epo_ops", "EPO Open Patent Services", ["epo_ops_key", "epo_ops_secret"]],
  ["comtrade", "UN Comtrade", ["comtrade_api_key"]],
] as const;

/** The key endpoints with no key saved. Gives the bodies that were sent. */
export async function mockSources(page: Page, change: Record<string, Record<string, unknown>> = {}) {
  const sent: { source: string; body: Record<string, unknown> }[] = [];
  const rows = Object.fromEntries(ROWS.map(([source, name, fields]) => [source, { source, name, fields, status: "not set", waiting_since: null, last_test: null, limit: source === "openalex" ? { amount: 1, free: 1, unit: "USD", period: "day" } : null, ...change[source] }]));
  await page.route("**/settings/sources", (r) => r.fulfill({ json: { sources: Object.values(rows) } }));
  await page.route("**/settings/sources/*", (r) => {
    const source = r.request().url().split("/").at(-1)!;
    const body = r.request().postDataJSON() as Record<string, unknown>;
    sent.push({ source, body });
    rows[source].status = body.action === "wait" ? "waiting" : body.action === "remove" ? "not set" : "set";
    return r.fulfill({ json: rows[source] });
  });
  await page.route("**/settings/sources/*/test", (r) => {
    const source = r.request().url().split("/").at(-2)!;
    return r.fulfill({ json: { ...rows[source], last_test: { result: "refused", message: "The service did not accept this key.", at: "2026-12-28T10:00:00Z" } } });
  });
  return sent;
}
