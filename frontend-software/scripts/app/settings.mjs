// Size change, repair, a damaged database and deleting, in a data folder that setup.mjs made. Usage: node scripts/app/settings.mjs <exe> <data folder>
import { existsSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "@playwright/test";
import { check, open, powershell, results, wait } from "./window.mjs";

const [exe, data] = process.argv.slice(2);
const files = (folder) => readdirSync(folder, { withFileTypes: true }).flatMap((f) => (f.isDirectory() ? files(join(folder, f.name)) : [join(folder, f.name)]));
const press = (page, name) => page.getByRole("button", { name, exact: true }).click();
const finished = async (w, ms) => {
  for (const end = Date.now() + ms; Date.now() < end; await wait(500)) {
    const { v } = await w.call("setup_state");
    if (!v.running) return v;
  }
  return null;
};
const ready = async (w, ms = 60_000) => {
  for (const end = Date.now() + ms; Date.now() < end; await wait(300)) {
    const { v } = await w.call("service");
    if (v.state === "ready") return v;
  }
  throw new Error("the service did not come back");
};
let app;
let model;
try {
  let w = await open(exe, data, 9336);
  app = w.app;
  const quick = process.env.FROM === "damage";
  await w.page.getByText(/New chat|A part is missing/).or(w.page.getByRole("link", { name: "Settings" })).first().waitFor({ timeout: 60_000 });
  if (await w.page.getByText("A part is missing").isVisible()) {
    await press(w.page, "Start the download");
    check("a half-changed runtime is put right", (await finished(w, 200_000))?.finished);
  }
  await w.page.getByRole("link", { name: "Settings" }).waitFor({ timeout: 60_000 });
  let service = await ready(w);
  const ask = async (path, method = "GET") => (await fetch(service.address + path, { method, headers: { Authorization: `Bearer ${service.token}` } })).json();
  if (!quick) {
  await w.page.getByRole("link", { name: "Settings" }).click();
  await w.page.getByText("Now installed: Basic").waitFor();
  await w.page.getByRole("radio", { name: /^Full Basic/ }).click();
  await press(w.page, "Change the size");
  await w.page.getByRole("heading", { name: "Fetching the parts" }).waitFor();
  const full = await finished(w, 400_000);
  check("the size grows to Full", full?.finished, JSON.stringify(full?.parts.map((p) => [p.id, p.step, p.note])) + w.seconds());
  service = await ready(w);
  await w.page.getByText("Now installed: Full.").waitFor({ timeout: 20_000 });
  const health = await ask("/health");
  check("the service knows the models", !JSON.stringify(health).includes("not installed"));

  const packages = join(data, "runtime", readdirSync(join(data, "runtime"))[0], "Lib", "site-packages");
  const hurt = join(packages, "yaml", "__init__.py");
  model = files(join(data, "models")).find((f) => f.endsWith("README.md"));
  const good = readFileSync(model);
  for (const f of [hurt, model]) {
    rmSync(f);
    writeFileSync(f, "raise SystemExit('damaged on purpose')");
  }
  await press(w.page, "Repair");
  await press(w.page, "Repair it");
  await wait(1500);
  const mended = await finished(w, 400_000);
  check("repair puts damaged files right", mended?.finished && !readFileSync(hurt, "utf8").includes("on purpose") && readFileSync(model).equals(good), JSON.stringify(mended?.parts.map((p) => [p.step, p.note])) + w.seconds());
  service = await ready(w);

  const before = (await ask("/companies")).total ?? (await ask("/companies")).companies.length;
  await w.page.getByLabel("Delete one company").selectOption({ index: 1 });
  await press(w.page, "Delete it");
  await w.page.getByRole("alertdialog").getByRole("button", { name: "Delete it" }).click();
  await w.page.getByText("The company is deleted").waitFor();
  const after = await ask("/companies");
  check("one company goes", (after.total ?? after.companies.length) === before - 1);
  if (process.env.SHOTS) await w.page.screenshot({ path: join(process.env.SHOTS, "settings.png") });
  }
  w.cross();
  await w.ended();

  const base = join(data, "user", "store.db");
  const bytes = readFileSync(base);
  bytes.fill(120, 0, 4096);
  writeFileSync(base, bytes);
  for (const side of ["-wal", "-shm"]) rmSync(base + side, { force: true });
  w = await open(exe, data, 9336);
  app = w.app;
  await w.page.getByRole("heading", { name: "Your data is damaged" }).waitFor({ timeout: 60_000 });
  check("a damaged database is said plainly", true);
  if (process.env.SHOTS) await w.page.screenshot({ path: join(process.env.SHOTS, "damaged.png") });
  await press(w.page, "Go back to the last backup");
  const back = await Promise.race([w.page.getByRole("link", { name: "Settings" }).waitFor({ timeout: 60_000 }).then(() => "back"), w.page.getByText("no backup").waitFor({ timeout: 60_000 }).then(() => "no backup")]);
  check("the last backup comes back", back === "back", back);

  await w.page.getByRole("link", { name: "Settings" }).click();
  await press(w.page, "Delete everything");
  await w.page.getByRole("alertdialog").getByRole("button", { name: "Delete everything" }).click();
  await w.ended(20_000);
  await wait(4000);
  const again = await chromium.connectOverCDP("http://127.0.0.1:9336");
  const page = again.contexts()[0].pages()[0];
  await page.getByText("Step 1 of 7").waitFor({ timeout: 20_000 });
  check("everything of the user is gone, the models stay", !existsSync(join(data, "user", ".env")) && !files(join(data, "user")).some((f) => f.endsWith(".db") && statSync(f).size > 0 && !f.includes("page")) && (!model || existsSync(model)));
  powershell(`Get-CimInstance Win32_Process -Filter "Name='foremanflow.exe'" | ? { $_.ExecutablePath -eq '${exe.replaceAll("/", "\\")}' } | % { (Get-Process -Id $_.ProcessId).CloseMainWindow() }`);
} catch (error) {
  check("the check itself", false, String(error).slice(0, 800));
} finally {
  app?.kill();
}
process.exit(results.bad ? 1 : 0);
