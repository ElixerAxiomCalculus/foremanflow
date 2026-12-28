import { ArrowLeft } from "lucide-react";
import { type ReactNode, useEffect, useRef } from "react";
import { Bearing } from "@/components/bearing/Bearing";
import { Button } from "@/components/ui/Button";
import { ThemeSwitch } from "@/components/ui/ThemeSwitch";

interface Props {
  step: number;
  names: string[];
  title: string;
  next: string;
  onNext: () => void;
  busy?: boolean;
  onBack?: () => void;
  aside?: ReactNode;
  children: ReactNode;
}

/** Full window of the first start. The bearing gains one ball at each step and is complete at the last. */
export function Guide({ step, names, title, next, onNext, busy, onBack, aside, children }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), [step]);
  return (
    <div className="grid h-dvh grid-cols-[minmax(300px,36%)_1fr]">
      <aside className="flex min-h-0 flex-col justify-between border-r p-8">
        <p className="text-lg">ForemanFlow</p>
        <Bearing className="mx-auto aspect-square w-full max-w-[300px]" speed={0.25} fps={24} balls={11 - names.length + step} />
        <ol aria-label="Steps">
          {names.map((name, i) => (
            <li key={name} aria-current={i + 1 === step ? "step" : undefined} className={`flex items-center gap-3 py-1 ${i + 1 === step ? "" : "text-muted"}`}>
              <span aria-hidden className={`size-2.5 shrink-0 rounded-full border ${i + 1 === step ? "border-red bg-red" : i + 1 < step ? "border-ink bg-ink" : "border-muted"}`} />
              {name}
              {i + 1 < step && <span className="sr-only">, done</span>}
            </li>
          ))}
        </ol>
      </aside>
      <main className="flex min-h-0 flex-col">
        <div className="flex justify-end px-8 pt-5">
          <ThemeSwitch />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-8 pb-8 lg:px-14">
          <div className="max-w-[720px]">
            <p className="text-muted">
              Step {step} of {names.length}
            </p>
            <h1 ref={heading} tabIndex={-1} className="title text-[clamp(60px,8vw,104px)] outline-none">
              {title}
            </h1>
            <div className="mt-6 grid gap-6">{children}</div>
          </div>
        </div>
        <footer className="flex items-center gap-3 border-t px-8 py-4 lg:px-14">
          {onBack && (
            <Button look="plain" fit="tight" onClick={onBack}>
              <ArrowLeft size={17} strokeWidth={1.5} aria-hidden />
              Back
            </Button>
          )}
          <div className="ml-auto text-muted">{aside}</div>
          <Button look="main" onClick={onNext} disabled={busy}>
            {next}
          </Button>
        </footer>
      </main>
    </div>
  );
}
