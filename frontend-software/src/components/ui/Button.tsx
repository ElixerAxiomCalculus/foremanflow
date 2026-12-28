import type { ComponentProps } from "react";
import { Slot } from "radix-ui";

const LOOKS = {
  main: "heavy bg-red-key text-on-red enabled:hover:bg-ink enabled:hover:text-ground [a&]:hover:bg-ink [a&]:hover:text-ground disabled:bg-line disabled:text-muted",
  line: "border hover:border-ink disabled:opacity-50",
  plain: "text-muted hover:text-ink disabled:opacity-50",
};
const FITS = { text: "px-5", tight: "px-2.5", icon: "w-11 shrink-0" };

interface Props extends ComponentProps<"button"> {
  look?: keyof typeof LOOKS;
  fit?: keyof typeof FITS;
  asChild?: boolean;
}

export function Button({ look = "line", fit = "text", asChild, className = "", ...rest }: Props) {
  const Tag = asChild ? Slot.Root : "button";
  return (
    <Tag
      className={`inline-flex min-h-11 items-center justify-center gap-2.5 rounded-full whitespace-nowrap transition-colors duration-200 ${LOOKS[look]} ${FITS[fit]} ${className}`}
      {...(asChild ? {} : { type: "button" as const })}
      {...rest}
    />
  );
}
