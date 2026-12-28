import { useState } from "react";
import { Fault } from "@/api/client";
import { Bearing } from "@/components/bearing/Bearing";
import { Drawing, MarginNote, RedCircle, SIGNATURE, Stroke } from "@/components/pen/Pen";
import { Button } from "@/components/ui/Button";
import { Choice, Field, Input, Select, TextArea, Tick, Toggle } from "@/components/ui/Field";
import { Ask, Pop, Sheet, Tip } from "@/components/ui/Layer";
import { Empty, Loading, Stamp, Trouble } from "@/components/ui/States";
import { ThemeSwitch } from "@/components/ui/ThemeSwitch";

const Part = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <section className="grid gap-5 border-t py-8">
    <h2 className="text-2xl">{title}</h2>
    {children}
  </section>
);

/** Every base part in each of its states, for development. */
export default function Components() {
  const [sheet, setSheet] = useState(false);
  const [ask, setAsk] = useState(false);
  const [choice, setChoice] = useState("brief");
  const [speed, setSpeed] = useState(0.3);
  return (
    <main className="mx-auto max-w-5xl px-5 py-10">
      <div className="mb-8 flex items-center justify-between">
        <h1 className="title text-[72px]">Parts</h1>
        <ThemeSwitch />
      </div>
      <Part title="Bearing">
        <div className="flex flex-wrap items-center gap-6">
          <Bearing className="size-60" speed={speed} />
          <Bearing className="size-24" speed={speed} />
          <Button onClick={() => setSpeed(0.3)}>Idle</Button>
          <Button onClick={() => setSpeed(1.5)}>Working</Button>
          <Button onClick={() => setSpeed(0)}>At an approval</Button>
        </div>
      </Part>
      <Part title="Pen">
        <div className="grid gap-10 sm:grid-cols-3">
          <Drawing viewBox="0 0 280 100" className="w-full">
            <Stroke d={SIGNATURE} red width={2.5} time={1600} />
          </Drawing>
          <MarginNote to={[-30, 70]} className="justify-self-center">
            a margin note
          </MarginNote>
          <div className="relative h-24 rounded-card border p-5">
            Circled once
            <RedCircle />
          </div>
        </div>
      </Part>
      <Part title="Buttons">
        <div className="flex flex-wrap gap-3">
          <Button look="main">Main</Button>
          <Button look="main" disabled>
            Main, off
          </Button>
          <Button>Line</Button>
          <Button disabled>Line, off</Button>
          <Button look="plain">Plain</Button>
          <Tip text="A short name" side="top">
            <Button>With a tip</Button>
          </Tip>
          <Pop trigger={<Button>Opens a slip</Button>}>Net sales 59.18 INR crore, page 80</Pop>
          <Button onClick={() => setSheet(true)}>Opens a sheet</Button>
          <Button onClick={() => setAsk(true)}>Asks again</Button>
        </div>
      </Part>
      <Part title="Fields">
        <div className="grid gap-5 sm:grid-cols-2">
          <Field label="Net sales" hint="INR crore" required>
            {(p) => <Input {...p} inputMode="decimal" />}
          </Field>
          <Field label="Materials consumed" warning="is 95.0% of sales, please check">
            {(p) => <Input {...p} defaultValue="41.2" />}
          </Field>
          <Field label="Export share" error="must lie between 0 and 100">
            {(p) => <Input {...p} defaultValue="140" />}
          </Field>
          <Field label="Stage">
            {(p) => (
              <Select {...p}>
                <option>operating</option>
              </Select>
            )}
          </Field>
          <Field label="Message">{(p) => <TextArea {...p} rows={3} />}</Field>
          <div>
            <Tick label="Listed on an exchange" defaultChecked />
            <Toggle label="Ask no outside source" defaultChecked />
            <Choice label="Length" value={choice} onChange={setChoice} options={[{ value: "brief", label: "Brief" }, { value: "full", label: "Full" }]} />
          </div>
        </div>
      </Part>
      <Part title="States">
        <Loading>Reading the companies</Loading>
        <Empty title="No files yet">Attach a file to a chat, or add one here.</Empty>
        <Trouble error={new Fault("offline", "")} onRetry={() => {}} />
        <Trouble error={new Fault("unauthorised", "")} />
        <Trouble error={new Fault("invalid_field", "Some fields are not valid", 422, [{ field: "net_sales", problem: "must be a number" }])} />
        <Trouble error={new Fault("internal_error", "Fault in the service", 500, null, "2d0510a9")} onRetry={() => {}} />
        <div>
          <Stamp />
        </div>
      </Part>
      <Sheet open={sheet} onOpenChange={setSheet} title="A sheet" about="It slides in from the side." foot={<Button look="main">Save</Button>}>
        Content
      </Sheet>
      <Ask open={ask} onOpenChange={setAsk} title="Stop this run?" about="It cannot go on afterwards." yes="Stop it" onYes={() => {}} />
    </main>
  );
}
