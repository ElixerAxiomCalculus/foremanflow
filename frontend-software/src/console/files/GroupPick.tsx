import { useQuery } from "@tanstack/react-query";
import { api, ask } from "@/api/client";
import { peerGroups } from "@/api/queries";
import { Field, Input, Select, Tick } from "@/components/ui/Field";

export interface GroupChoice {
  /** An existing group, "new", or nothing yet. */
  id: string;
  name: string;
  invented: boolean;
}
export const NO_GROUP: GroupChoice = { id: "", name: "", invented: false };
export const chosen = ({ id, name }: GroupChoice) => (id === "new" ? !!name.trim() : !!id);

/** The id of the chosen group; a new one is made first. */
export async function groupId({ id, name, invented }: GroupChoice): Promise<string> {
  if (id !== "new") return id;
  return (await ask(api.POST("/peer-groups", { body: { name: name.trim(), synthetic: invented } }))).group_id;
}

/** Names the one peer group that a shared file belongs to. */
export function GroupPick({ value, onChange }: { value: GroupChoice; onChange: (choice: GroupChoice) => void }) {
  const { data } = useQuery(peerGroups);
  return (
    <>
      <Field label="Peer group" required hint="Only companies that use this group are compared with these firms">
        {(p) => (
          <Select {...p} value={value.id} onChange={(e) => onChange({ ...value, id: e.target.value })}>
            <option value="">Choose a group</option>
            {data?.groups.map((g) => (
              <option key={g.group_id} value={g.group_id}>
                {g.name}
                {g.synthetic ? " (synthetic)" : ""}
              </option>
            ))}
            <option value="new">A new group</option>
          </Select>
        )}
      </Field>
      {value.id === "new" && (
        <>
          <Field label="Name of the new group" hint="For example the industry of these firms" required>
            {(p) => <Input {...p} value={value.name} maxLength={200} onChange={(e) => onChange({ ...value, name: e.target.value })} />}
          </Field>
          <Tick label="This is invented test data" checked={value.invented} onCheckedChange={(v) => onChange({ ...value, invented: v === true })} />
        </>
      )}
    </>
  );
}
