import { Check, ChevronDown, CircleAlert, TriangleAlert } from "lucide-react";
import { Checkbox, RadioGroup, Switch } from "radix-ui";
import { type ComponentProps, type ReactNode, useId } from "react";

const box =
  "min-h-11 w-full rounded-xl border border-muted bg-transparent px-3.5 transition-colors duration-200 placeholder:text-muted hover:border-ink focus-visible:border-ink disabled:opacity-50 aria-invalid:border-red";

interface FrameProps {
  label: string;
  hint?: string;
  error?: string;
  warning?: string;
  required?: boolean;
  children: (props: { id: string; "aria-invalid": boolean; "aria-describedby"?: string }) => ReactNode;
}

/** Label, field, and the words that belong to it. */
export function Field({ label, hint, error, warning, required, children }: FrameProps) {
  const id = useId();
  const note = error ?? warning ?? hint;
  return (
    <div className="grid content-start gap-1.5">
      <label htmlFor={id} className="flex justify-between gap-3">
        {label}
        {required && <span className="text-muted">needed</span>}
      </label>
      {children({ id, "aria-invalid": !!error, "aria-describedby": note ? `${id}-note` : undefined })}
      {note && (
        <p id={`${id}-note`} className={`flex gap-2 text-sm ${error || warning ? "text-ink" : "text-muted"}`}>
          {error && <CircleAlert size={16} className="mt-0.5 shrink-0 text-red" aria-hidden />}
          {!error && warning && <TriangleAlert size={16} className="mt-0.5 shrink-0" aria-hidden />}
          <span>
            {error ? "Error: " : warning ? "Please check: " : ""}
            {note}
          </span>
        </p>
      )}
    </div>
  );
}

export const Input = ({ className = "", ...rest }: ComponentProps<"input">) => <input className={`${box} ${className}`} {...rest} />;
export const TextArea = ({ className = "", ...rest }: ComponentProps<"textarea">) => (
  <textarea className={`${box} resize-y py-2.5 ${className}`} {...rest} />
);

export function Select({ className = "", children, ...rest }: ComponentProps<"select">) {
  return (
    <span className={`relative block ${className}`}>
      <select className={`${box} appearance-none bg-ground pr-10`} {...rest}>
        {children}
      </select>
      <ChevronDown size={18} strokeWidth={1.5} className="pointer-events-none absolute top-1/2 right-3.5 -translate-y-1/2" aria-hidden />
    </span>
  );
}

export function Tick({ label, ...rest }: { label: ReactNode } & ComponentProps<typeof Checkbox.Root>) {
  const id = useId();
  return (
    <div className="flex min-h-11 items-center gap-3">
      <Checkbox.Root id={id} className="relative grid size-6 shrink-0 place-items-center rounded-md border border-muted before:absolute before:-inset-2.5 hover:border-ink data-[state=checked]:border-ink data-[state=checked]:bg-ink" {...rest}>
        <Checkbox.Indicator>
          <Check size={16} strokeWidth={2} className="text-ground" aria-hidden />
        </Checkbox.Indicator>
      </Checkbox.Root>
      <label htmlFor={id}>{label}</label>
    </div>
  );
}

export function Toggle({ label, ...rest }: { label: string } & ComponentProps<typeof Switch.Root>) {
  const id = useId();
  return (
    <div className="flex min-h-11 items-center justify-between gap-4">
      <label htmlFor={id}>{label}</label>
      <Switch.Root id={id} className="relative h-7 w-12 shrink-0 rounded-full border border-muted transition-colors duration-200 before:absolute before:-inset-2 data-[state=checked]:border-ink data-[state=checked]:bg-ink" {...rest}>
        <Switch.Thumb className="block size-4.5 translate-x-1 rounded-full bg-ink transition-transform duration-200 data-[state=checked]:translate-x-6 data-[state=checked]:bg-ground" />
      </Switch.Root>
    </div>
  );
}

interface ChoiceProps<T extends string> {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
}

/** A few choices side by side. */
export function Choice<T extends string>({ label, value, options, onChange }: ChoiceProps<T>) {
  return (
    <RadioGroup.Root aria-label={label} value={value} onValueChange={(v) => onChange(v as T)} className="inline-flex rounded-full border p-1">
      {options.map((o) => (
        <RadioGroup.Item
          key={o.value}
          value={o.value}
          className="min-h-10 rounded-full px-4 whitespace-nowrap text-muted transition-colors duration-200 hover:text-ink data-[state=checked]:bg-ink data-[state=checked]:text-ground"
        >
          {o.label}
        </RadioGroup.Item>
      ))}
    </RadioGroup.Root>
  );
}
