import { X } from "lucide-react";
import { AlertDialog, Dialog, Popover, Tooltip } from "radix-ui";
import type { ReactNode } from "react";
import { Button } from "./Button";

interface SheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  about?: string;
  side?: "left" | "right";
  wide?: boolean;
  children: ReactNode;
  foot?: ReactNode;
}

/** A sheet of paper that slides in from a side. */
export function Sheet({ open, onOpenChange, title, about, side = "right", wide, children, foot }: SheetProps) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="veil fixed inset-0 z-40 bg-black/60" />
        <Dialog.Content
          data-side={side}
          {...(about ? {} : { "aria-describedby": undefined })}
          className={`sheet fixed inset-y-0 z-50 flex w-full flex-col bg-ground outline-none ${wide ? "sm:max-w-[640px]" : "sm:max-w-[460px]"} ${side === "right" ? "right-0 sm:border-l" : "left-0 sm:border-r"}`}
        >
          <header className="flex items-start gap-4 border-b px-6 py-5">
            <div className="mr-auto">
              <Dialog.Title className="text-xl">{title}</Dialog.Title>
              {about && <Dialog.Description className="mt-1 text-muted">{about}</Dialog.Description>}
            </div>
            <Dialog.Close asChild>
              <Button look="plain" fit="icon" aria-label="Close" className="-my-2 -mr-3">
                <X size={20} strokeWidth={1.5} aria-hidden />
              </Button>
            </Dialog.Close>
          </header>
          <div data-lenis-prevent className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
            {children}
          </div>
          {foot && <footer className="flex flex-wrap items-center gap-3 border-t px-6 py-4">{foot}</footer>}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

interface AskProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  about: string;
  yes: string;
  no?: string;
  onYes: () => void;
  also?: { text: string; then: () => void };
}

/** Asks once more before something final. */
export function Ask({ open, onOpenChange, title, about, yes, no = "Go back", onYes, also }: AskProps) {
  return (
    <AlertDialog.Root open={open} onOpenChange={onOpenChange}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="veil fixed inset-0 z-50 bg-black/60" />
        <AlertDialog.Content className="veil fixed top-1/2 left-1/2 z-50 w-[calc(100%-40px)] max-w-md -translate-1/2 rounded-card border bg-surface p-7 outline-none">
          <AlertDialog.Title className="text-xl">{title}</AlertDialog.Title>
          <AlertDialog.Description className="mt-2 text-muted">{about}</AlertDialog.Description>
          <div className="mt-6 flex flex-wrap gap-3">
            <AlertDialog.Action asChild>
              <Button look="main" onClick={onYes}>
                {yes}
              </Button>
            </AlertDialog.Action>
            {also && (
              <AlertDialog.Action asChild>
                <Button onClick={also.then}>{also.text}</Button>
              </AlertDialog.Action>
            )}
            <AlertDialog.Cancel asChild>
              <Button>{no}</Button>
            </AlertDialog.Cancel>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}

export function Pop({ trigger, children }: { trigger: ReactNode; children: ReactNode }) {
  return (
    <Popover.Root>
      <Popover.Trigger asChild>{trigger}</Popover.Trigger>
      <Popover.Portal>
        <Popover.Content sideOffset={8} collisionPadding={16} className="veil z-50 w-80 rounded-xl border border-muted bg-ground p-4 outline-none">
          {children}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

export function Tip({ text, side = "right", children }: { text: string; side?: "right" | "top"; children: ReactNode }) {
  return (
    <Tooltip.Provider delayDuration={250}>
      <Tooltip.Root>
        <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
        <Tooltip.Portal>
          <Tooltip.Content side={side} sideOffset={8} className="veil z-50 rounded-lg border border-muted bg-ground px-3 py-1.5 text-sm">
            {text}
          </Tooltip.Content>
        </Tooltip.Portal>
      </Tooltip.Root>
    </Tooltip.Provider>
  );
}
