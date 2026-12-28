import { CircleAlert, Lock, Users } from "lucide-react";
import type { ReactNode } from "react";
import type { Message } from "./chats";
import { Problems } from "./files/FileForm";
import { FILE_STATUS, kindLabel } from "./files/kinds";

export const You = ({ children }: { children: ReactNode }) => (
  <p className="ml-auto w-fit max-w-[85%] rounded-card rounded-br-md bg-surface px-5 py-3 whitespace-pre-wrap [overflow-wrap:anywhere]">{children}</p>
);
export const Card = ({ children, className = "" }: { children: ReactNode; className?: string }) => (
  <div className={`rounded-card border bg-surface p-6 ${className}`}>{children}</div>
);

export function FileNote({ file }: { file: Extract<Message, { kind: "file" }> }) {
  const bad = file.status === "failed" || file.status === "partial";
  return (
    <Card>
      <p className="flex items-center gap-2.5 [overflow-wrap:anywhere]">
        {bad && <CircleAlert size={18} className="shrink-0 text-red" aria-hidden />}
        {file.name}
      </p>
      <p className="figures mt-1 text-muted">
        {kindLabel(file.type)}. {FILE_STATUS[file.status] ?? file.status}
        {file.records > 0 && `, ${file.records} records`}.
      </p>
      <p className="mt-1 flex items-center gap-2 text-muted">
        {file.private ? <Lock size={15} aria-hidden /> : <Users size={15} aria-hidden />}
        {file.private ? "Private to this company" : "Shared with every company in this installation"}
      </p>
      <Problems problems={file.problems} />
    </Card>
  );
}
