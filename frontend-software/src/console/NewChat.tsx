import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type UIEvent, useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { api, ask } from "@/api/client";
import { company as companyQuery, companies, intakeForm, runs } from "@/api/queries";
import { useDesk } from "@/app/desk";
import { Bearing } from "@/components/bearing/Bearing";
import { Button } from "@/components/ui/Button";
import { Sheet } from "@/components/ui/Layer";
import { Loading, Trouble } from "@/components/ui/States";
import { FileNote, You } from "./Bubble";
import { isQuestion, type Slip, useDraft } from "./chats";
import { Composer } from "./Composer";
import { loadDemo } from "./demo";
import { FileForm } from "./files/FileForm";
import { CompanyPick } from "./intake/CompanyPick";
import { FormSheet } from "./intake/FormSheet";
import { toDraft } from "./intake/profile";
import { Ready } from "./intake/Ready";
import { SlipCard } from "./intake/SlipCard";
import { LinkState } from "./LinkState";

const DEMO = "Try the synthetic demo";
const PLAN = "Start from a plan";
const OWN = "Analyse my company";

export default function NewChat() {
  const { messages, companyId, stage, say, patch } = useDraft();
  const [form, setForm] = useState(false);
  const [attach, setAttach] = useState(false);
  const [offline, setOffline] = useState(false);
  const spec = useQuery({ ...intakeForm, enabled: messages.length > 0 });
  const saved = useQuery(companyQuery(companyId));
  const lastRun = useQuery({ ...runs(1), enabled: !messages.length });
  const names = useQuery({ ...companies, enabled: !messages.length });
  const store = useQueryClient();
  const go = useNavigate();
  const end = useRef<HTMLDivElement>(null);
  const seen = useRef({ top: 0, atEnd: true });
  const ready = !!saved.data && !!spec.data;
  useEffect(() => {
    seen.current.atEnd = true;
    if (messages.length) end.current?.scrollIntoView({ block: "end" });
  }, [messages.length, companyId, ready]);
  // Parts of the card arrive later, so the page stays at its end until the reader scrolls up.
  const follow = useCallback((list: HTMLDivElement) => {
    const watch = new ResizeObserver(() => {
      if (seen.current.atEnd) end.current?.scrollIntoView({ block: "end" });
    });
    watch.observe(list);
    return () => watch.disconnect();
  }, []);
  const scrolled = ({ currentTarget: box }: UIEvent<HTMLDivElement>) => {
    const near = box.scrollHeight - box.scrollTop - box.clientHeight < 24;
    if (near) seen.current.atEnd = true;
    else if (box.scrollTop < seen.current.top) seen.current.atEnd = false;
    seen.current.top = box.scrollTop;
  };

  const interview = useMutation({
    mutationFn: ({ text, id }: { text: string; id: string }) => ask(api.POST("/chat/intake", { body: { message: text.slice(0, 2000), company_id: id } })),
    onSuccess: (reply) => {
      if (reply.mode === "form") {
        say({ kind: "agent", text: `The language model is not available, so please use the form. ${reply.question}` });
        return;
      }
      const slips = reply.proposed.map((p): Slip => {
        const value = Array.isArray(p.value) ? p.value.join(", ") : String(p.value);
        return { ...(p as unknown as Slip), id: crypto.randomUUID(), value, unit_missing: !!p.unit_missing, state: "open" };
      });
      if (slips.length) say({ kind: "slips", slips });
      say({ kind: "agent", text: reply.question });
    },
  });
  const demo = useMutation({
    mutationFn: loadDemo,
    onSuccess: (id) => {
      void store.invalidateQueries();
      setOffline(true);
      patch({ companyId: id });
      say({ kind: "agent", text: "The synthetic company and its peers are ready. All of it is invented for tests." });
    },
  });

  const hear = (text: string, id: string) => {
    if (isQuestion(text)) {
      patch({ question: text.slice(0, 500) });
      say({ kind: "agent", text: "I keep this question. The report will answer it from its checked findings." });
    } else if (id) interview.mutate({ text, id });
  };
  const send = (text: string) => {
    say({ kind: "you", text });
    if (text === DEMO) return demo.mutate();
    if (text === PLAN) return patch({ stage: "plan_only" });
    if (text !== OWN) hear(text, companyId);
  };
  const example = useDesk((s) => s.example);
  useEffect(() => {
    if (!example) return;
    useDesk.setState({ example: false });
    send(DEMO);
    // Sent once, when the guide asked for it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [example]);
  const pick = (id: string, name: string) => {
    patch({ companyId: id });
    say({ kind: "agent", text: `${name} it is. Tell me its figures in your own words, or open the full form.` });
    const first = messages.find((m) => m.kind === "you" && ![OWN, PLAN, DEMO].includes(m.text) && !isQuestion(m.text));
    if (first?.kind === "you") interview.mutate({ text: first.text, id });
  };

  const file = () => {
    setAttach(true);
    if (!companyId) say({ kind: "agent", text: "Choose the company first. The file then goes to the peer group of this company." });
  };

  const sheets = (
    <>
      {saved.data && form && (
        <FormSheet
          company={toDraft(saved.data, companyId)}
          open={form}
          onOpenChange={setForm}
          onSaved={() => say({ kind: "agent", text: "The company is saved." })}
        />
      )}
      {/* A file belongs to the group of a company, so the company comes first. */}
      <Sheet open={attach && !!companyId} onOpenChange={setAttach} title="Attach a file">
        <FileForm
          companyId={companyId || undefined}
          onSent={(f) => {
            setAttach(false);
            say({ kind: "file", name: f.name, type: f.kind, status: f.status, records: f.records, private: f.private, problems: f.problems });
          }}
        />
      </Sheet>
    </>
  );

  if (!messages.length) {
    const last = lastRun.data?.runs[0];
    const lastName = last && names.data?.companies.find((c) => c.company_id === last.company_id)?.name;
    return (
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto">
        <div className="mx-auto flex w-full max-w-[760px] flex-1 flex-col items-center justify-center gap-6 px-5 py-8">
          <Bearing className="size-[190px] md:size-[230px]" speed={0.3} />
          <h1 className="title -mt-2 text-center text-[clamp(56px,15vw,72px)] md:text-[92px] md:whitespace-nowrap">What shall we measure?</h1>
          <Composer placeholder="Tell me about your company, or ask what you want to know" max={2000} onSend={send} onAttach={file} />
          <div className="flex flex-wrap justify-center gap-2.5">
            {[OWN, PLAN, DEMO].map((s) => (
              <Button key={s} onClick={() => send(s)}>
                {s}
              </Button>
            ))}
            {last && (
              <Button onClick={() => void go(`/console/run/${last.run_id}`)} className="max-w-full">
                <span className="truncate">Continue: {lastName ?? "last run"}</span>
              </Button>
            )}
          </div>
          <LinkState />
        </div>
        {sheets}
      </main>
    );
  }

  return (
    <main className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto" onScroll={scrolled}>
        <div ref={follow} className="mx-auto grid max-w-[760px] gap-5 px-5 py-8">
          <h1 className="sr-only">New analysis</h1>
          <Bearing className="size-[88px]" speed={0.3} />
          {messages.map((m, i) => {
            if (m.kind === "you") return <You key={i}>{m.text}</You>;
            if (m.kind === "agent") return <p key={i} className="max-w-prose">{m.text}</p>;
            if (m.kind === "file") return <FileNote key={i} file={m} />;
            return (
              <div key={i} className="grid gap-3">
                {spec.data && m.slips.map((s) => <SlipCard key={s.id} slip={s} form={spec.data} companyId={companyId} />)}
              </div>
            );
          })}
          {demo.isPending && <Loading>Loading the synthetic company and its peers</Loading>}
          {demo.error && <Trouble error={demo.error} onRetry={() => demo.mutate()} />}
          {interview.isPending && <Loading>Reading your words</Loading>}
          {interview.error && <Trouble error={interview.error} onRetry={() => interview.mutate(interview.variables!)} />}
          {!companyId && !demo.isPending && !demo.error && <CompanyPick stage={stage} onPick={pick} />}
          {companyId && (saved.error ?? spec.error) && <Trouble error={saved.error ?? spec.error} onRetry={() => void saved.refetch().then(() => spec.refetch())} />}
          {companyId && saved.data && spec.data && <Ready key={String(offline)} company={toDraft(saved.data, companyId)} form={spec.data} offlineAtFirst={offline} onForm={() => setForm(true)} />}
          <div ref={end} />
        </div>
      </div>
      <div className="mx-auto w-full max-w-[760px] px-5 pb-5">
        <Composer placeholder={companyId ? "Give a figure, or ask a question for the report" : "Or tell me more about it"} max={2000} busy={interview.isPending} onSend={send} onAttach={file} />
      </div>
      {sheets}
    </main>
  );
}
