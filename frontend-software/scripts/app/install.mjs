// Installs a finished installer, sets up Basic, runs the synthetic example, compares its figures and removes everything.
// Usage: node scripts/app/install.mjs <ForemanFlow-Setup.exe> <empty data folder>
import { cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, rmSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { check, open, powershell, results, wait } from "./window.mjs";

const [setup, data] = process.argv.slice(2).map((p) => resolve(p));
const home = join(process.env.LOCALAPPDATA, "ForemanFlow");
const exe = join(home, "foremanflow.exe");
if (existsSync(exe)) throw new Error("ForemanFlow is installed here; this test would replace it");
if (existsSync(join(data, "user"))) throw new Error("The data folder must not hold user data yet");
mkdirSync(data, { recursive: true });
process.env.FOREMANFLOW_DATA_DIR = data;
const quiet = (file, ...words) => powershell(`Start-Process -Wait -FilePath '${file}' -ArgumentList '${words.join("','")}'`);
const until = async (good, ms) => {
  for (const end = Date.now() + ms; Date.now() < end; await wait(500)) {
    const found = await good().catch(() => null);
    if (found) return found;
  }
  return null;
};

try {
  quiet(setup, "/S");
  check("it installs without questions", existsSync(exe) && existsSync(join(home, "THIRD_PARTY_LICENSES.txt")));
  const w = await open(exe, data, 9342);
  await w.page.getByText(/Step \d of 7|What ForemanFlow does/).first().waitFor({ timeout: 60_000 });
  check("the guide opens", true, w.seconds());
  await w.call("prefs_save", { changes: { setup_step: 5, size: "basic", auto_download: false } });
  await w.call("setup_start", { size: "basic", repair: false });
  const done = await until(async () => (await w.call("setup_state")).v.finished, 900_000);
  check("Basic is set up", done, done ? w.seconds() : JSON.stringify((await w.call("setup_state")).v));
  await w.call("prefs_save", { changes: { setup_done: true, setup_step: 7 } });
  const service = await until(async () => { const { v } = await w.call("service"); return v.state === "ready" ? v : null; }, 180_000);
  check("the service answers", service, w.seconds());
  const ask = async (path, body) => (await fetch(service.address + path, { method: body ? "POST" : "GET", headers: { Authorization: `Bearer ${service.token}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) })).json();

  await w.page.reload();
  await w.page.getByRole("button", { name: "Try the synthetic demo" }).click({ timeout: 60_000 });
  await w.page.getByRole("button", { name: "Start analysis" }).click({ timeout: 90_000 });
  await w.page.waitForURL(/console\/run\//);
  const run = w.page.url().split("/").at(-1);
  for (const gate of ["C1", "C2", "C3"]) {
    const waits = await until(async () => { const r = await ask(`/runs/${run}`); return r.status === "waiting" && r.pending_approval?.gate === gate ? r : null; }, 600_000);
    check(`the run waits at ${gate}`, waits, w.seconds());
    await ask(`/runs/${run}/approvals/${gate}`, { decision: "approve" });
    await until(async () => (await ask(`/runs/${run}`)).status !== "waiting", 20_000);
  }
  check("the run finishes", await until(async () => (await ask(`/runs/${run}`)).status === "finished", 600_000), (await ask(`/runs/${run}`)).status);
  check("the report is on the screen", await w.page.getByRole("heading", { name: "Position" }).waitFor({ timeout: 60_000 }).then(() => true, () => false));
  if (process.env.SHOTS) {
    await w.page.setViewportSize({ width: 1440, height: 900 }).catch(() => {});
    await wait(4000);
    await w.page.screenshot({ path: join(process.env.SHOTS, "report.png") });
  }
  check("no errors in the window", !w.faults.length, w.faults.join(" | ").slice(0, 500));
  w.cross();
  await w.ended(60_000);

  // The installed code and packages, beside the scripts of this copy.
  const place = mkdtempSync(join(tmpdir(), "ff-"));
  for (const part of ["app", "config", "prompts"]) cpSync(join(home, "backend", part), join(place, part), { recursive: true });
  for (const part of ["scripts", "tests"]) cpSync(fileURLToPath(new URL(`../../../backend/${part}`, import.meta.url)), join(place, part), { recursive: true });
  const runtime = join(data, "runtime", readdirSync(join(data, "runtime"))[0]);
  const python = [join(runtime, "Scripts", "python.exe"), join(runtime, ".venv", "Scripts", "python.exe")].find(existsSync);
  const env = { ...process.env, FOREMANFLOW_DATA_DIR: join(place, "data"), PYTHON_DOTENV_DISABLED: "1", PYTHONUTF8: "1" };
  const figures = spawnSync(python, ["scripts/synthetic_figures.py", ...(process.env.CI ? ["--near"] : [])], { cwd: place, env, encoding: "utf8", timeout: 900_000, maxBuffer: 1e8 });
  check("the figures are the stored ones", figures.status === 0, (figures.stdout.trim() || figures.stderr.slice(-1500)).slice(0, 3000));
  rmSync(place, { recursive: true, force: true, maxRetries: 5 });
} catch (error) {
  check("the check itself", false, String(error).slice(0, 900));
} finally {
  powershell(`Get-Process foremanflow -ErrorAction SilentlyContinue | ? { $_.Path -eq '${exe}' } | Stop-Process -Force; exit 0`);
  if (existsSync(join(home, "uninstall.exe"))) {
    quiet(join(home, "uninstall.exe"), "/S", "/DELETEAPPDATA");
    check("nothing is left after removal", await until(async () => !existsSync(home) && !existsSync(data), 90_000), [home, data].filter(existsSync).join(" "));
  }
}
process.exit(results.bad ? 1 : 0);
