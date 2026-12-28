import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Ask } from "@/components/ui/Layer";
import { clearChats } from "./chats";

export function ClearChats() {
  const [ask, setAsk] = useState(false);
  const [cleared, setCleared] = useState(false);
  return (
    <>
      <p className="text-muted">Questions and answers are kept on this computer. Runs, companies and reports stay in the service.</p>
      <Button className="justify-self-start" onClick={() => setAsk(true)}>
        Clear local chat history
      </Button>
      <p role="status">{cleared && "The local chat history is cleared."}</p>
      <Ask
        open={ask}
        onOpenChange={setAsk}
        title="Clear the local chat history?"
        about="Your questions and the answers shown here are deleted. Runs and reports stay."
        yes="Clear it"
        onYes={() => void clearChats().then(() => setCleared(true))}
      />
    </>
  );
}
