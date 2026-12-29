import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { TextArea } from "@/components/ui/Field";
import { call } from "./desk";

const REPO = "https://github.com/ElixerAxiomCalculus/foremanflow";
const ANSWERS: [string, string][] = [
  ["A part of the report says unknown", "Its data was not found, or its source has no key. Settings, Data sources shows which keys are set."],
  ["My company uses a proxy", "The downloads use the proxy of Windows. The data services are asked directly, with a fixed address, so a network that only allows a proxy blocks them. The calculations and your own files work without them."],
  ["The internet was away during a run", "The run goes on with what it has and marks the missing parts. Start it again later for a full report."],
  ["The computer slept during a run", "The run goes on after waking up. If the service stopped, it starts again and the run continues from its last saved step."],
  ["Does it fit my industry?", "The cost comparison works for any industry with a good peer file. The technology part and the industry codes exist only for bearings and some manufacturers."],
  ["Which firms is my company compared with?", "Only those of its peer group. A file that you add for a company goes to its group. You can choose another group on the start card."],
  ["It is slow, or parts are left out", "The computer may be short of memory. Close other programs, or choose a smaller size in the settings."],
  ["Sentences look plain", "Then the language model is off or not installed. The figures are the same with and without it."],
  ["Something is missing or damaged", "Settings, Size of the installation, Repair checks every part and fetches the damaged ones again. Your data is not touched."],
];

export default function Help() {
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const make = async () => {
    setBusy(true);
    setNote("");
    await call<string>("report_text").then(setText).catch((e: unknown) => setNote(String(e)));
    setBusy(false);
  };
  const keep = () =>
    call<string | null>("report_save", { text })
      .then((path) => path && setNote(`Saved as ${path}. Nothing was sent.`))
      .catch((e: unknown) => setNote(String(e)));
  return (
    <main className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto max-w-[760px] px-5 py-10 md:px-10">
        <h1 className="mb-8 text-3xl">Help</h1>
        <dl>
          {ANSWERS.map(([q, a]) => (
            <div key={q} className="border-t py-4">
              <dt className="text-lg">{q}</dt>
              <dd className="mt-1 text-muted">{a}</dd>
            </div>
          ))}
        </dl>
        <section className="grid gap-4 border-t py-8">
          <h2 className="text-xl">Report a problem</h2>
          <p>
            This writes a file with versions, the check of this computer and the last lines of the logs. Keys, company names and figures are left out. Read it, change it if you want, save it, and send it yourself as an <a href={`${REPO}/issues`} className="underline">issue on GitHub</a>. Issues there are public.
          </p>
          <Button className="justify-self-start" disabled={busy} onClick={() => void make()}>
            Create a problem report
          </Button>
          {text && (
            <>
              <TextArea aria-label="Problem report" rows={16} spellCheck={false} value={text} onChange={(e) => setText(e.target.value)} className="figures text-sm" />
              <Button look="main" className="justify-self-start" onClick={() => void keep()}>
                Save the file
              </Button>
            </>
          )}
          <p role="status" className="break-all empty:hidden">
            {note}
          </p>
        </section>
        <p className="border-t py-8 text-muted">
          ForemanFlow has the MIT licence. It is built on <a href={`${REPO}/blob/main/THIRD_PARTY_NOTICES.md`} className="underline">the work of many others</a>.
        </p>
      </div>
    </main>
  );
}
