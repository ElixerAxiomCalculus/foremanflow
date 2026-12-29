import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { company as companyQuery, intakeForm } from "@/api/queries";
import { Button } from "@/components/ui/Button";
import { FormSheet } from "./FormSheet";
import { formFields, toDraft } from "./profile";

/** Opens the company form at a figure that the report misses. */
export function FieldLinks({ companyId, ids }: { companyId: string; ids: string[] }) {
  const [at, setAt] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const form = useQuery({ ...intakeForm, enabled: ids.length > 0 });
  const company = useQuery({ ...companyQuery(companyId), enabled: ids.length > 0 });
  if (!ids.length || !form.data || !company.data) return null;
  const fields = formFields(form.data).filter((f) => ids.includes(f.id));
  return (
    <div className="flex flex-wrap items-center gap-x-1">
      {fields.map((f) => (
        <Button key={f.id} look="plain" fit="tight" className="-ml-2.5 underline underline-offset-4" onClick={() => setAt(f.id)}>
          Fill in: {f.label}
        </Button>
      ))}
      {saved && (
        <span role="status" className="text-muted">
          Saved. A new run uses it.
        </span>
      )}
      {at && <FormSheet company={toDraft(company.data, companyId)} at={at} open onOpenChange={() => setAt(null)} onSaved={() => setSaved(true)} />}
    </div>
  );
}
