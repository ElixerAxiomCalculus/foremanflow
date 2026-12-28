import { useEffect, useState } from "react";
import { inApp, useDesk } from "@/app/desk";
import type { Gate } from "../chats";
import { GATES } from "./gates";

const KEY = "notify";
const can = () => "Notification" in window && Notification.permission !== "denied";
const wanted = () => can() && Notification.permission === "granted" && localStorage.getItem(KEY) === "on";

/** Asks the browser to tell the user about a decision while the page is hidden. */
export function useNotice(gate: Gate | null) {
  const [on, setOn] = useState(wanted);
  const desk = useDesk((s) => s.prefs?.notify ?? false);
  useEffect(() => {
    if (inApp || !on || !gate || !document.hidden) return;
    const note = new Notification("A decision is needed", { body: GATES[gate].ask, tag: "gate" });
    note.onclick = () => window.focus();
    return () => note.close();
  }, [on, gate]);
  const set = async (next: boolean) => {
    const ok = next && (await Notification.requestPermission()) === "granted";
    localStorage.setItem(KEY, ok ? "on" : "off");
    setOn(ok);
  };
  // The app has its own notices, which cover every run.
  if (inApp) return { possible: true, on: desk, set: (next: boolean) => useDesk.getState().save({ notify: next }) };
  return { possible: can(), on, set };
}
