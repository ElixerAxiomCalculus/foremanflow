// Installs a test version, updates it twice (the second one is broken) and removes it. Usage: node scripts/app/update.mjs <work folder> <data folder>
import { execSync, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { join, resolve } from "node:path";
import { chromium } from "@playwright/test";
import { check, open, powershell, results, wait } from "./window.mjs";

const [work, data] = process.argv.slice(2).map((p) => resolve(p));
const home = join(process.env.LOCALAPPDATA, "ForemanFlow");
if (existsSync(join(home, "foremanflow.exe"))) throw new Error("ForemanFlow is installed here; this test would replace it");
if (existsSync(join(data, "user"))) throw new Error("The data folder must not hold user data yet");
process.env.FOREMANFLOW_DATA_DIR = data;
const target = process.env.CARGO_TARGET_DIR ?? "src-tauri/target";
const PORT = 9341;
const versions = { "1.0.0": [], "1.0.1": ["lock", "database"], "1.0.2": ["lock", "database", "broken"] };
const setup = (v) => join(work, `ForemanFlow-${v}.exe`);
mkdirSync(work, { recursive: true });

if (!Object.keys(versions).every((v) => existsSync(setup(v)))) {
  const key = join(work, "test.key");
  execSync(`npx tauri signer generate --ci --force -p "" -w "${key}"`, { stdio: "ignore" });
  for (const [i, [version, changes]] of Object.entries(versions).entries()) {
    const config = {
      version,
      build: { beforeBuildCommand: `node scripts/app/stage.mjs && node scripts/app/patch.mjs ${version} ${changes.join(" ")}${i ? "" : " && npm run build"}` },
      plugins: { updater: { pubkey: readFileSync(`${key}.pub`, "utf8").trim(), endpoints: ["http://127.0.0.1:8377/latest.json"], dangerousInsecureTransportProtocol: true } },
    };
    writeFileSync(join(work, "config.json"), JSON.stringify(config));
    const done = spawnSync(`npx tauri build --debug --bundles nsis --config "${join(work, "config.json")}"`, { shell: true, encoding: "utf8", env: { ...process.env, TAURI_SIGNING_PRIVATE_KEY: readFileSync(key, "utf8"), TAURI_SIGNING_PRIVATE_KEY_PASSWORD: "" } });
    if (done.status) throw new Error(`${version} was not built: ${(done.stdout + done.stderr).slice(-1500)}`);
    const made = join(target, "debug", "bundle", "nsis", `ForemanFlow_${version}_x64-setup.exe`);
    for (const end of ["", ".sig"]) writeFileSync(setup(version) + end, readFileSync(made + end));
    console.log(`     ${version} is built, ${(statSync(setup(version)).size / 1e6).toFixed(0)} MB`);
  }
}

let offered = null;
const server = createServer((request, reply) => {
  if (request.url !== "/latest.json") return reply.end(readFileSync(join(work, request.url)));
  if (!offered) return reply.writeHead(204).end();
  const { version, signature } = offered;
  const release = { version, date: "2026-12-29", summary: "A test version.", added: ["A test entry."], changed: [], fixed: [] };
  reply.end(JSON.stringify({ version, pub_date: "2026-12-29T00:00:00Z", size: statSync(setup(version)).size, releases: [release], platforms: { "windows-x86_64": { url: `http://127.0.0.1:8377/ForemanFlow-${version}.exe`, signature } } }));
});
await new Promise((r) => server.listen(8377, "127.0.0.1", r));
const signature = (v) => readFileSync(`${setup(v)}.sig`, "utf8");
const exe = join(home, "foremanflow.exe");
const env = { FOREMANFLOW_DATA_DIR: data, HTTPS_PROXY: "", HTTP_PROXY: "" };
const until = async (good, ms) => {
  for (const end = Date.now() + ms; Date.now() < end; await wait(400)) {
    const found = await good().catch(() => null);
    if (found) return found;
  }
  return null;
};
/** The window that another program opened. */
const join_ = async (ms) => {
  const page = await until(async () => {
    const browser = await chromium.connectOverCDP(`http://127.0.0.1:${PORT}`);
    const p = browser.contexts()[0].pages()[0];
    return p && (await p.evaluate(() => "__TAURI_INTERNALS__" in window)) ? p : null;
  }, ms);
  if (!page) throw new Error("the window did not come back");
  return { page, call: (c, a) => page.evaluate(([c, a]) => window.__TAURI_INTERNALS__.invoke(c, a).then((v) => ({ v }), (e) => ({ e: String(e) })), [c, a]) };
};
const serving = async (w, ms) => {
  const ready = await until(async () => { const { v } = await w.call("service"); return v.state === "ready" ? v : null; }, ms);
  if (!ready) throw new Error(`the service did not start: ${JSON.stringify({ ...(await w.call("service")).v, token: undefined })}`);
  return ready;
};
const asker = (service) => async (path, body) => (await fetch(service.address + path, { method: body ? "POST" : "GET", headers: { Authorization: `Bearer ${service.token}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) })).json();
const closeAll = () => powershell(`Get-Process foremanflow -ErrorAction SilentlyContinue | ? { $_.Path -eq '${exe}' } | % { $null = $_.CloseMainWindow() }; exit 0`);
const running = () => powershell(`@(Get-Process foremanflow -ErrorAction SilentlyContinue | ? { $_.Path -eq '${exe}' }).Count`) !== "0";
const gone = (ms) => until(async () => !running(), ms);
const quiet = (file, ...words) => powershell(`Start-Process -Wait -FilePath '${file}' -ArgumentList '${words.join("','")}'`);

try {
  const small = Date.now();
  quiet(setup("1.0.0"), "/S");
  check("it installs without questions", existsSync(exe) && existsSync(join(home, "uv.exe")) && existsSync(join(home, "backend", "uv.lock")), `${Date.now() - small} ms`);
  let w = await open(exe, data, PORT, env);
  await w.page.getByText(/Step \d of 7|Starting|New chat/).first().waitFor({ timeout: 30_000 }).catch(() => {});
  await w.call("prefs_save", { changes: { setup_step: 5, size: "basic", auto_download: true } });
  await w.call("setup_start", { size: "basic", repair: false });
  check("the parts are there", await until(async () => (await w.call("setup_state")).v.finished, 300_000), w.seconds());
  await w.call("prefs_save", { changes: { setup_done: true, setup_step: 7, seen_version: "1.0.0" } });
  let service = await serving(w, 90_000);
  let ask = asker(service);
  const runtimes = () => readdirSync(join(data, "runtime")).length;
  const before = runtimes();
  await w.page.reload();
  await w.page.getByRole("button", { name: "Try the synthetic demo" }).click({ timeout: 30_000 });
  await w.page.getByRole("button", { name: "Start analysis" }).click({ timeout: 60_000 });
  await w.page.waitForURL(/console\/run\//);
  const runId = w.page.url().split("/").at(-1);

  offered = { version: "1.0.1", signature: signature("1.0.2") };
  await w.call("update_check");
  const refused = (await w.call("update_state")).v;
  check("a wrong signature is refused", refused.state === "available" && refused.note.includes("signature"), JSON.stringify(refused));
  offered = { version: "1.0.1", signature: signature("1.0.1") };
  await w.call("update_check");
  check("the update is fetched and its news are known", await until(async () => { const { v } = await w.call("update_state"); return v.state === "ready" && v.releases[0].added.length === 1; }, 30_000));
  check("the run waits for its first approval", await until(async () => (await ask(`/runs/${runId}`)).status === "waiting", 60_000));
  const second = await ask("/runs", { company_id: (await ask(`/runs/${runId}`)).company_id, offline: true });
  const blocked = await w.call("update_install");
  check("no update during a run", /run is still moving/.test(blocked.e ?? ""), JSON.stringify(blocked));
  await until(async () => !["queued", "running", "resuming"].includes((await ask(`/runs/${second.run_id}`)).status), 60_000);
  await ask("/settings/sources/openalex", { action: "save", values: { openalex_api_key: "synthetic-key-for-this-test" } });

  await w.page.getByRole("link", { name: /Updates/ }).click();
  if (process.env.SHOTS) await w.page.screenshot({ path: join(process.env.SHOTS, "update.png") });
  const closed = w.page.waitForEvent("close", { timeout: 60_000 });
  await w.page.getByRole("button", { name: "Update now" }).click();
  await closed;
  w = await join_(120_000);
  const about = await until(async () => { const { v } = await w.call("about"); return v.version === "1.0.1" ? v : null; }, 60_000);
  check("it comes back as 1.0.1", about && !about.old, JSON.stringify(about));
  service = await serving(w, 300_000);
  ask = asker(service);
  check("changed packages went into a new folder beside the old one", runtimes() === before + 1, `${runtimes()}`);
  const kept = await ask(`/runs/${runId}`);
  check("company, run and key are still there", kept.status === "waiting" && (await ask("/companies")).companies.length === 1 && (await ask("/settings/sources")).sources.find((s) => s.source === "openalex").status === "set", kept.status);
  check("the database was saved before its change", readdirSync(join(data, "user", "backups")).some((f) => f.startsWith("update-")));
  check("the news are offered", await w.page.getByText("ForemanFlow is now version 1.0.1.").waitFor({ timeout: 20_000 }).then(() => true, () => false));

  offered = { version: "1.0.2", signature: signature("1.0.2") };
  await w.call("update_check");
  await until(async () => (await w.call("update_state")).v.state === "ready", 30_000);
  await w.call("update_at_close", { on: true });
  closeAll();
  await gone(60_000);
  const installed = () => powershell(`(Get-Item '${exe}').VersionInfo.ProductVersion`);
  check("it updates while it closes, and stays closed", (await until(async () => installed().startsWith("1.0.2"), 60_000)) && (await wait(3000), !running()), installed());
  w = await open(exe, data, PORT, env);
  w = (await until(async () => { const now = await join_(5000); const { v } = await now.call("about"); return v.old ? now : null; }, 120_000)) ?? w;
  const back = (await w.call("about")).v;
  check("a broken version gives way to the one before", back.version === "1.0.2" && back.old === "1.0.1", JSON.stringify(back));
  service = await serving(w, 60_000);
  ask = asker(service);
  check("nothing is lost on the way back", (await ask(`/runs/${runId}`)).status === "waiting");
  check("it says so", await w.page.getByText("Version 1.0.2 did not start here").waitFor({ timeout: 20_000 }).then(() => true, () => false));
  await wait(4000);
  if (process.env.SHOTS) await w.page.screenshot({ path: join(process.env.SHOTS, "back.png") });
  closeAll();
  await gone(20_000);

  quiet(join(home, "uninstall.exe"), "/S");
  await until(async () => !existsSync(exe), 60_000);
  await wait(2000);
  const left = () => readdirSync(data).join();
  check("removing it keeps the data and takes the large parts", await until(async () => left() === "user", 60_000), left());
  check("the companies are still there", !existsSync(exe) && existsSync(join(data, "user", "store.db")));
  quiet(setup("1.0.1"), "/S");
  quiet(join(home, "uninstall.exe"), "/S", "/DELETEAPPDATA");
  await until(async () => !existsSync(data), 60_000);
  check("with the box ticked the data goes too", !existsSync(data) && !existsSync(exe));
} catch (error) {
  check("the check itself", false, String(error).slice(0, 900));
} finally {
  closeAll();
  if (existsSync(join(home, "uninstall.exe"))) {
    if (!(await gone(15_000))) powershell(`Get-Process foremanflow -ErrorAction SilentlyContinue | ? { $_.Path -eq '${exe}' } | Stop-Process -Force; exit 0`);
    quiet(join(home, "uninstall.exe"), "/S");
  }
  server.close();
}
process.exit(results.bad ? 1 : 0);
