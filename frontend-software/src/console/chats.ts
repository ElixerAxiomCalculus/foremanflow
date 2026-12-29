import { clear, createStore, get, set } from "idb-keyval";
import { create } from "zustand";
import type { Answer } from "@/api/queries";
import type { Stage } from "./intake/profile";
import type { Peers, Scope } from "./run/gates";

export interface Slip {
  id: string;
  field_id: string;
  label: string;
  value: string;
  unit: string | null;
  unit_missing: boolean;
  quote: string;
  /** The financial year that the words name. */
  period?: string | null;
  state: "open" | "saved" | "dropped";
}
export type Message =
  | { kind: "you"; text: string }
  | { kind: "agent"; text: string }
  | { kind: "slips"; slips: Slip[] }
  | { kind: "file"; name: string; type: string; status: string; records: number; private: boolean; problems: Record<string, unknown>[] };

export interface Asked {
  id: string;
  question: string;
  state: "waiting" | "asking" | "done" | "failed";
  answer?: Answer;
  fault?: string;
}
export type Gate = "C1" | "C2" | "C3";
export interface GateNote {
  gate: Gate;
  decision: "approve" | "edit" | "reject";
  note: string;
  at: string;
  edits?: Record<string, unknown>;
}
/** What this browser keeps of one run; the rest comes from the service. */
export interface RunChat {
  before: Message[];
  question: string;
  asked: Asked[];
  decided?: GateNote[];
  // The service shows scope and peers only while their gate is open.
  seen?: { scope?: Scope; peers?: Peers };
}

const box = createStore("foremanflow", "chats");
export const loadChat = (runId: string) => get<RunChat>(runId, box).catch(() => undefined);
export const saveChat = (runId: string, chat: RunChat) => set(runId, chat, box).catch(() => {});
export const clearChats = () => clear(box);

interface Draft {
  messages: Message[];
  companyId: string;
  question: string;
  stage: Stage;
  say: (...messages: Message[]) => void;
  patch: (change: Partial<Pick<Draft, "companyId" | "question" | "stage" | "messages">>) => void;
  editSlip: (id: string, change: Partial<Slip>) => void;
  reset: () => void;
}
const blank = { messages: [], companyId: "", question: "", stage: "operating" as Stage };

/** The chat before a run starts; it lasts until the page is closed. */
export const useDraft = create<Draft>((update) => ({
  ...blank,
  say: (...messages) => update((d) => ({ messages: [...d.messages, ...messages] })),
  patch: (change) => update(change),
  editSlip: (id, change) =>
    update((d) => ({
      messages: d.messages.map((m) => (m.kind === "slips" ? { ...m, slips: m.slips.map((s) => (s.id === id ? { ...s, ...change } : s)) } : m)),
    })),
  reset: () => update(blank),
}));

const STARTS = /^(what|why|how|which|who|where|when|is|are|can|could|do|does|did|should|will|would)\b/i;
export const isQuestion = (text: string) => /\?\s*$/.test(text) || STARTS.test(text.trim());
