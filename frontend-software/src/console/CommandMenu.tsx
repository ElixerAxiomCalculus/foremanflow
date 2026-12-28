import { useQuery } from "@tanstack/react-query";
import { Command } from "cmdk";
import { useNavigate } from "react-router";
import { companies, runs } from "@/api/queries";
import { transport } from "@/api/transport";
import { inApp } from "@/app/desk";
import { useTheme } from "@/app/theme";
import type { Panel } from "./Shell";
import { day, RUN_STATUS } from "./words";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onPanel: (panel: Panel) => void;
  onFresh: () => void;
}
const row = "flex min-h-11 cursor-pointer items-center justify-between gap-4 rounded-lg px-3 data-[selected=true]:bg-ink data-[selected=true]:text-ground";
const group = "[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:text-sm [&_[cmdk-group-heading]]:text-muted";

/** Everything that can be done, by its name. */
export function CommandMenu({ open, onOpenChange, onPanel, onFresh }: Props) {
  const go = useNavigate();
  const toggle = useTheme((s) => s.toggle);
  const list = useQuery({ ...runs(), enabled: open });
  const firms = useQuery({ ...companies, enabled: open });
  const names = Object.fromEntries(firms.data?.companies.map((c) => [c.company_id, c.name]) ?? []);
  const act = (work: () => void) => () => {
    onOpenChange(false);
    work();
  };
  return (
    <Command.Dialog
      open={open}
      onOpenChange={onOpenChange}
      label="Command menu"
      overlayClassName="veil fixed inset-0 z-50 bg-black/60"
      contentClassName="veil fixed top-[14%] left-1/2 z-50 w-[calc(100%-40px)] max-w-xl -translate-x-1/2 overflow-hidden rounded-card border border-muted bg-ground"
    >
      <Command.Input placeholder="What do you want to do?" className="w-full border-b bg-transparent px-6 py-5 text-lg outline-none placeholder:text-muted" />
      <Command.List className="max-h-[52vh] overflow-y-auto p-2">
        <Command.Empty className="px-3 py-6 text-muted">Nothing fits.</Command.Empty>
        <Command.Group heading="Do" className={group}>
          <Command.Item className={row} onSelect={act(onFresh)}>New chat</Command.Item>
          <Command.Item className={row} onSelect={act(() => void go("/console/files"))}>Files</Command.Item>
          <Command.Item className={row} onSelect={act(() => void go("/console/reviews"))}>Reviews</Command.Item>
          <Command.Item className={row} onSelect={() => onPanel("history")}>History</Command.Item>
          <Command.Item className={row} onSelect={inApp ? act(() => void go("/console/settings")) : () => onPanel("settings")}>Settings</Command.Item>
          {inApp && <Command.Item className={row} onSelect={act(() => void go("/console/updates"))}>Updates</Command.Item>}
          {inApp && <Command.Item className={row} onSelect={act(() => void go("/console/help"))}>Help</Command.Item>}
          <Command.Item className={row} onSelect={act(toggle)}>Change the theme</Command.Item>
          {transport().mode === "recorded" && <Command.Item className={row} onSelect={act(() => void go("/"))}>Back to the site</Command.Item>}
        </Command.Group>
        {!!list.data?.runs.length && (
          <Command.Group heading="Open a run" className={group}>
            {list.data.runs.map((r) => (
              <Command.Item key={r.run_id} value={`${names[r.company_id]} ${day(r.created_at)} ${r.run_id}`} className={`${row} max-md:flex-col max-md:items-start max-md:justify-center max-md:gap-0 max-md:py-2`} onSelect={act(() => void go(`/console/run/${r.run_id}`))}>
                <span className="max-w-full truncate">{names[r.company_id] ?? "Unknown company"}</span>
                <span className="figures shrink-0 text-sm">
                  {day(r.created_at)}, {(RUN_STATUS[r.status] ?? r.status).toLowerCase()}
                </span>
              </Command.Item>
            ))}
          </Command.Group>
        )}
      </Command.List>
    </Command.Dialog>
  );
}
