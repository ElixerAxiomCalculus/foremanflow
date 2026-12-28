import { useCallback, useEffect, useState } from "react";
import { type Asked, loadChat, type RunChat, saveChat } from "../chats";

const BLANK: RunChat = { before: [], question: "", asked: [] };

/** A question that was on its way when the page was closed. */
const broken = (a: Asked): Asked => (a.state === "asking" ? { ...a, state: "failed", fault: "The page was closed before the answer came." } : a);

/** What this browser keeps of a run; every change is stored at once. */
export function useChat(runId: string) {
  const [chat, setChat] = useState<RunChat | null>(null);
  useEffect(() => {
    let on = true;
    void loadChat(runId).then((saved) => on && setChat(saved ? { ...saved, asked: saved.asked.map(broken) } : BLANK));
    return () => {
      on = false;
    };
  }, [runId]);
  useEffect(() => {
    if (chat && chat !== BLANK) void saveChat(runId, chat);
  }, [chat, runId]);
  const change = useCallback((edit: (chat: RunChat) => RunChat) => setChat((c) => edit(c ?? BLANK)), []);
  return [chat, change] as const;
}
