import { create } from "zustand";

/** True in the Windows app, false in a browser. */
export const inApp = "__TAURI_INTERNALS__" in globalThis;

export type Service =
  | { state: "off" | "starting" }
  | { state: "ready"; address: string; token: string; restarts: number }
  | { state: "stopped"; reason: "runtime" | "start" | "slow" | "ended" | "newer_database" | "migration" | "damaged_database"; detail: string };

export type Size = "basic" | "full" | "qwen";

export interface Computer {
  windows: string;
  windows_fits: boolean;
  memory_gb: number;
  cores: number;
  processor: string;
  graphics: string;
  graphics_gb: number;
  browser: "Edge" | "Chrome" | null;
  disk: string;
  free_gb: number;
  suggested: Size;
}

export interface Part {
  id: "packages" | "models" | "qwen";
  step: "waiting" | "loading" | "checking" | "checked" | "paused" | "needs_ollama" | "failed";
  done: number;
  total: number;
  note: string;
}

/** The downloads of the shell. */
export interface Progress {
  running: boolean;
  parts: Part[];
  finished: boolean;
  /** The size that these parts are for; empty before the first start. */
  size: Size | "";
}

export interface Prefs {
  name: string;
  company: string;
  size: Size;
  heavy_dir: string | null;
  setup_step: number;
  setup_done: boolean;
  notify: boolean;
  contact_name: string;
  contact_email: string;
  auto_download: boolean;
  beta: boolean;
  skip_version: string;
  seen_version: string;
}

export interface Release {
  version: string;
  date: string | null;
  summary: string;
  added: string[];
  changed: string[];
  fixed: string[];
}

export interface News {
  state: "none" | "checking" | "available" | "loading" | "ready" | "";
  version: string;
  size: number;
  done: number;
  releases: Release[] | null;
  at_close: boolean;
  checked: number;
  note: string;
}

export interface About {
  version: string;
  old: string | null;
  can_go_back: string | null;
}

/** Runs one of the few commands that the shell offers. */
export async function call<T>(command: string, args?: Record<string, unknown>): Promise<T> {
  const { invoke } = await import("@tauri-apps/api/core");
  return invoke<T>(command, args);
}

/** Listens until the returned function is called. */
export function hear<T = null>(event: string, then: (payload: T) => void): () => void {
  let gone = false;
  let stop: (() => void) | undefined;
  void import("@tauri-apps/api/event")
    .then(({ listen }) => listen<T>(event, (e) => then(e.payload)))
    .then((end) => (gone ? end() : (stop = end)));
  return () => {
    gone = true;
    stop?.();
  };
}

interface Desk {
  service: Service;
  setup: Progress;
  news: News;
  about: About | null;
  prefs: Prefs | null;
  /** The guide asked for the synthetic example. */
  example: boolean;
  save: (changes: Partial<Prefs>) => Promise<void>;
}

export const useDesk = create<Desk>((set) => ({
  service: { state: "starting" },
  setup: { running: false, parts: [], finished: false, size: "" },
  news: { state: "none", version: "", size: 0, done: 0, releases: null, at_close: false, checked: 0, note: "" },
  about: null,
  prefs: null,
  example: false,
  save: async (changes) => set({ prefs: await call<Prefs>("prefs_save", { changes }) }),
}));

/** A version that waits for the user's yes. */
export const useNews = () => useDesk((s) => ["available", "loading", "ready"].includes(s.news.state));

/** Opens links in the user's browser; the shell decides which addresses it accepts. */
export function catchLinks() {
  document.addEventListener("click", (e) => {
    const link = (e.target as Element | null)?.closest?.("a[href]");
    if (!(link instanceof HTMLAnchorElement) || link.origin === location.origin || link.protocol === "blob:") return;
    e.preventDefault();
    void call("open_link", { address: link.href }).catch(() => undefined);
  });
}
