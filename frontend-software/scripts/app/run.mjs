// One synthetic run in the app, with closing and coming back. Usage: node scripts/app/run.mjs <exe> <data folder>
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { alive, check, open, powershell, results, tree, wait } from "./window.mjs";

const [exe, data] = process.argv.slice(2);
let w = await open(exe, data);
const LONG = { timeout: 90_000 };
const gate = (name) => w.page.getByRole("region", { name: `Approval: ${name}` });
const shown = () => powershell(`(Get-Process -Id ${w.app.pid}).MainWindowTitle`) === "ForemanFlow";
const question = () => w.page.getByRole("alertdialog", { name: "A run is still moving" });

try {
  await w.page.getByRole("button", { name: "Try the synthetic demo" }).click(LONG);
  await w.page.getByRole("button", { name: "Start analysis" }).click(LONG);
  // The run exists once its page is open.
  await w.page.waitForURL(/console\/run\//, LONG);
  w.cross();
  await question().waitFor({ timeout: 10_000 });
  check("closing asks while a run moves", true);
  await w.page.getByRole("button", { name: "Keep it running" }).click();
  await wait(700);
  check("the app stays without its window", alive(w.app.pid) && !shown());
  spawn(exe, [], { env: { ...process.env, FOREMANFLOW_DATA_DIR: data } });
  for (let i = 0; i < 50 && !shown(); i++) await wait(100);
  check("a second start brings the window back", shown());
  await gate("Scope and variables").getByRole("button", { name: "Approve" }).or(gate("Scope and variables").getByRole("button", { name: /go on/ })).first().click(LONG);
  await gate("Peers").waitFor(LONG);
  for (const firm of ["03", "05", "09"]) await gate("Peers").getByRole("radiogroup", { name: `Synthetic Firm ${firm}` }).getByRole("radio", { name: "Include" }).click();
  await gate("Peers").getByRole("button", { name: /Save changes and go on|Approve these peers/ }).click();
  await wait(1500);
  const python = tree(w.app.pid).filter((r) => r[2] === "python.exe");
  w.cross();
  await question().waitFor({ timeout: 10_000 });
  const address = w.page.url();
  await w.page.getByRole("button", { name: "Stop for now" }).click();
  check("stopping ends the app", (await w.ended()) === 0);
  await wait(500);
  check("and its service", !python.some((r) => alive(r[0])), `${python.length} processes`);

  w = await open(exe, data);
  await w.page.getByRole("button", { name: "New chat" }).waitFor(LONG);
  await w.page.evaluate((url) => location.assign(url), address);
  await gate("Final report").waitFor(LONG);
  check("the run went on by itself", true, w.seconds());
  await gate("Final report").getByRole("button", { name: "Release the report" }).click();
  await w.page.getByText("Run finished").waitFor(LONG);
  await w.page.locator("figure svg[data-chart]").first().waitFor();
  if (process.env.SHOT) await w.page.screenshot({ path: process.env.SHOT });
  const button = w.page.getByRole("button", { name: "PDF", exact: true });
  if (!(await button.isVisible())) await w.page.getByRole("button", { name: "Export" }).click();
  const [file] = await Promise.all([w.page.waitForEvent("download", { timeout: 60_000 }), button.click()]);
  check("the PDF is exported", readFileSync(await file.path(), "latin1").startsWith("%PDF"), file.suggestedFilename());
  check("no page errors", w.faults.filter((f) => !/ERR_CONNECTION|ERR_EMPTY|ERR_INCOMPLETE/.test(f)).length === 0, w.faults.join("\n").slice(0, 800));
  w.cross();
  check("closing without a run ends at once", (await w.ended(5000)) === 0);
} catch (error) {
  if (process.env.SHOT) await w.page.screenshot({ path: process.env.SHOT }).catch(() => undefined);
  check("the check itself", false, String(error).slice(0, 900));
} finally {
  w.app.kill();
}
process.exit(results.bad ? 1 : 0);
