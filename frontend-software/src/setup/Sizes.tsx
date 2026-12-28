import { Check, TriangleAlert } from "lucide-react";
import { RadioGroup } from "radix-ui";
import type { Computer, Size } from "@/app/desk";

/** Measured on Windows 11 in December 2026; `disk` is what stays, `load` is what is fetched, in GB. */
export const SIZES: { id: Size; name: string; text: string; load: number; disk: number; memory: number; needs: string }[] = [
  { id: "basic", name: "Basic", text: "All calculations, and reports with fixed sentences.", load: 0.6, disk: 1.8, memory: 8, needs: "8 GB of memory" },
  { id: "full", name: "Full", text: "Basic, and small models that read your documents.", load: 7.1, disk: 9.2, memory: 16, needs: "16 GB of memory" },
  { id: "qwen", name: "Full with Qwen", text: "Full, and a language model that reads and words your sentences. It needs Ollama, a free program.", load: 14.4, disk: 18.4, memory: 16, needs: "16 GB of memory and a graphics card with 8 GB" },
];
export const sizeOf = (id: Size) => SIZES.find((s) => s.id === id)!;

/** What will be slow or tight. It never blocks a choice. */
export function warnings(id: Size, pc: Computer): string[] {
  const size = sizeOf(id);
  const out: string[] = [];
  if (pc.memory_gb < size.memory - 1) out.push(`This computer has ${pc.memory_gb.toFixed(0)} GB of memory. Reading documents will be slow, and some parts may be left out when memory is short.`);
  if (id === "qwen" && pc.graphics_gb < 7.5) out.push("Qwen will run without enough graphics memory. An answer can take minutes.");
  if (pc.free_gb < size.disk + 1) out.push(`It needs about ${size.disk} GB of disk space, and ${pc.free_gb.toFixed(0)} GB is free here. Free some space, or choose another drive.`);
  return out;
}

export function Checks({ pc }: { pc: Computer }) {
  const rows = [
    { good: pc.windows_fits, text: pc.windows_fits ? pc.windows : `${pc.windows}. ForemanFlow is made for Windows 10 22H2 and later.` },
    { good: pc.memory_gb >= 7, text: `${pc.memory_gb.toFixed(0)} GB of memory` },
    { good: pc.free_gb >= 3, text: `${pc.free_gb.toFixed(0)} GB of free disk space` },
    { good: true, text: `${pc.processor || "Processor"}, ${pc.cores} threads` },
    { good: pc.graphics_gb >= 7.5, text: pc.graphics ? `${pc.graphics}, ${pc.graphics_gb.toFixed(0)} GB${pc.graphics_gb >= 7.5 ? "" : ". Only Qwen needs more"}` : "No graphics card found. Only Qwen needs one." },
    { good: !!pc.browser, text: pc.browser ? `${pc.browser} is installed` : "Neither Edge nor Chrome was found. The PDF of a report and some web pages need one of them." },
  ];
  return (
    <ul className="grid gap-1.5 sm:grid-cols-2">
      {rows.map((r) => (
        <li key={r.text} className="flex gap-2.5">
          {r.good ? <Check size={18} className="mt-1 shrink-0" aria-label="Fits" /> : <TriangleAlert size={18} className="mt-1 shrink-0 text-red" aria-label="Please note" />}
          <span className="min-w-0">{r.text}</span>
        </li>
      ))}
    </ul>
  );
}

export function SizeChoice({ value, onChange, pc }: { value: Size; onChange: (size: Size) => void; pc: Computer }) {
  return (
    <>
      <RadioGroup.Root value={value} onValueChange={(v) => onChange(v as Size)} aria-label="Size of the installation" className="grid gap-3">
        {SIZES.map((s) => (
          <RadioGroup.Item key={s.id} value={s.id} className="group grid grid-cols-[auto_1fr_auto] gap-x-4 rounded-card border bg-surface p-5 text-left transition-colors duration-200 hover:border-muted data-[state=checked]:border-ink">
            <span className="mt-1.5 size-4 rounded-full border border-muted group-data-[state=checked]:border-[5px] group-data-[state=checked]:border-red" aria-hidden />
            <span>
              <span className="block text-lg">{s.name}</span>
              <span className="block">{s.text}</span>
              <span className="figures block text-muted">
                {s.load} GB to fetch, {s.disk} GB on the disk, {s.needs}
              </span>
            </span>
            {s.id === pc.suggested && <span className="text-muted">Suggested</span>}
          </RadioGroup.Item>
        ))}
      </RadioGroup.Root>
      <div role="status" className="grid gap-2 empty:hidden">
        {warnings(value, pc).map((w) => (
          <p key={w} className="flex gap-2.5">
            <TriangleAlert size={18} className="mt-1 shrink-0 text-red" aria-hidden />
            {w}
          </p>
        ))}
      </div>
    </>
  );
}
