import { createContext, useContext, useEffect, useRef } from "react";
import { useStill } from "@/app/hooks";
import { RedCircle } from "@/components/pen/Pen";
import { useSource } from "../run/SourceSheet";
import type { Sentence } from "./model";

/** The sentence that the red pen circles now; `turn` grows with every click. */
export const Focus = createContext<{ id: string; turn: number } | null>(null);

interface MarkProps {
  claim: string;
  onClick: () => void;
}
/** Small number of a claim behind a sentence. */
export const ClaimMark = ({ claim, onClick }: MarkProps) => (
  <button
    type="button"
    onClick={onClick}
    aria-label={`Claim ${claim.slice(1)}`}
    className="figures relative ml-1 inline-block min-w-6 rounded-md border px-1 text-center align-super text-[12px] leading-[18px] text-muted transition-colors duration-200 before:absolute before:-inset-x-1 before:-inset-y-3 hover:border-ink hover:text-ink"
  >
    {claim.slice(1)}
  </button>
);

function One({ id, sentence }: { id: string; sentence: Sentence }) {
  const source = useSource();
  const focus = useContext(Focus);
  const still = useStill();
  const box = useRef<HTMLSpanElement>(null);
  const mine = focus?.id === id;
  useEffect(() => {
    if (mine) box.current?.scrollIntoView({ block: "center", behavior: still ? "auto" : "smooth" });
  }, [mine, focus?.turn, still]);
  if (!sentence.claims.length) return <span>{sentence.text} </span>;
  return (
    <span ref={box} className={mine ? "relative my-3 inline-block" : ""}>
      {/* A real button cannot flow with the text around it. */}
      <span
        role="button"
        tabIndex={0}
        onClick={() => source.claims(sentence.claims)}
        onKeyDown={(e) => {
          if (e.key !== "Enter" && e.key !== " ") return;
          e.preventDefault();
          source.claims(sentence.claims);
        }}
        className="cursor-pointer decoration-muted decoration-1 underline-offset-4 [overflow-wrap:anywhere] hover:underline"
      >
        {sentence.text}
      </span>
      <span className="whitespace-nowrap">
        {sentence.claims.map((c) => (
          <ClaimMark key={c} claim={c} onClick={() => source.claims([c])} />
        ))}
      </span>{" "}
      {mine && <RedCircle key={focus.turn} />}
    </span>
  );
}

export const Sentences = ({ id, sentences }: { id: string; sentences: Sentence[] }) => sentences.map((s, i) => <One key={i} id={`${id}:${i}`} sentence={s} />);
