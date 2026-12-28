import { ArrowUp, Paperclip } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/Button";

interface Props {
  placeholder: string;
  max: number;
  least?: number;
  busy?: boolean;
  note?: string;
  onSend: (text: string) => void;
  onAttach?: () => void;
}

/** The one input of every chat. Enter sends, Shift and Enter makes a new line. */
export function Composer({ placeholder, max, least = 1, busy, note, onSend, onAttach }: Props) {
  const [text, setText] = useState("");
  const send = () => {
    if (text.trim().length < least || busy) return;
    onSend(text.trim());
    setText("");
  };
  return (
    <form
      className="w-full rounded-card border bg-surface p-3 transition-colors duration-200 focus-within:border-ink"
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
    >
      <textarea
        aria-label="Your message"
        rows={2}
        maxLength={max}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            send();
          }
        }}
        placeholder={placeholder}
        className="block w-full resize-none bg-transparent px-3 pt-2 text-lg outline-none placeholder:text-muted"
      />
      <div className="mt-2 flex items-center justify-between gap-3">
        {onAttach ? (
          <Button look="plain" fit="tight" onClick={onAttach}>
            <Paperclip size={18} strokeWidth={1.5} aria-hidden />
            Attach a file
          </Button>
        ) : (
          <p className="pl-3 text-sm text-muted">{note}</p>
        )}
        <Button look="main" type="submit" disabled={text.trim().length < least || busy} aria-label="Send" fit="icon">
          <ArrowUp size={20} strokeWidth={1.75} aria-hidden />
        </Button>
      </div>
    </form>
  );
}
