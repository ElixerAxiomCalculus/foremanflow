// Protection of the app and its service. Usage: node scripts/app/check.mjs <exe> <data folder>
import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { alive, check, open, powershell, results, tree, wait } from "./window.mjs";

const [exe, data] = process.argv.slice(2);
const { app, page, faults, call, seconds } = await open(exe, data, 9333, { DATABASE_URL: "sqlite:///wrong.db" });

try {
  await page.getByText(/Starting|New chat/).first().waitFor();
  console.log(`     window with content ${seconds()}`);
  await page.getByRole("button", { name: "New chat" }).waitFor({ timeout: 60_000 });
  check("the service answers", true, seconds());
  const { v: service } = await call("service");
  const ask = (path, headers) => fetch(service.address + path, { headers }).then((r) => r.status);
  const token = { Authorization: `Bearer ${service.token}` };
  check("the token is needed", (await ask("/health", {})) === 401 && (await ask("/health", { Authorization: "Bearer x" })) === 401);
  check("a foreign page is refused", (await ask("/health", { ...token, Origin: "http://localhost:3000" })) === 403);
  check("the app is accepted", (await ask("/health", { ...token, Origin: "http://tauri.localhost" })) === 200);
  check("the token is not in the page address", !page.url().includes(service.token), page.url());
  const commands = powershell("(Get-CimInstance Win32_Process).CommandLine -join '|'");
  check("the token is in no command line", !commands.includes(service.token));
  const files = (folder) => readdirSync(folder, { withFileTypes: true }).flatMap((f) => (f.isDirectory() ? files(join(folder, f.name)) : [join(folder, f.name)]));
  const held = files(join(data, "user")).filter((f) => { try { return statSync(f).size < 2e7 && readFileSync(f).includes(service.token); } catch { return false; } });
  check("the token is in no file", held.length === 0, held.join());
  check("eval is refused", await page.evaluate(() => new Promise((r) => setTimeout(() => { try { new Function("return 1")(); r(false); } catch { r(true); } }))));
  check("other addresses cannot be asked", await page.evaluate(() => fetch("https://example.com").then(() => false, () => true)));
  for (const [command, args] of [["plugin:opener|open_url", { url: "https://example.com" }], ["plugin:opener|open_path", { path: "C:\\Windows" }], ["plugin:shell|execute", {}], ["plugin:fs|read_text_file", { path: "C:\\Windows\\win.ini" }], ["plugin:window|close", {}], ["open_link", { address: "https://example.com" }], ["open_link", { address: "file:///C:/Windows/system32/calc.exe" }]])
    check(`refused: ${command} ${args.address ?? ""}`, "e" in (await call(command, args)));
  check("a second start ends at once", (() => { const t = Date.now(); execFileSync(exe, [], { env: { ...process.env, FOREMANFLOW_DATA_DIR: data }, timeout: 15_000 }); return Date.now() - t < 15_000; })());

  const engine = tree(app.pid).filter((r) => r[2] === "python.exe");
  process.kill(Number(engine.at(-1)[0]));
  await page.getByText("stopped and starts again").waitFor({ timeout: 10_000 });
  await page.getByText("stopped and starts again").waitFor({ state: "hidden", timeout: 60_000 });
  const { v: again } = await call("service");
  check("a dead service comes back with a new token", again.state === "ready" && again.restarts === 1 && again.token !== service.token);
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT });
  check("no page errors", faults.filter((f) => !/ERR_CONNECTION|example\.com|unsafe-eval|Failed to fetch/.test(f)).length === 0, faults.join("\n").slice(0, 1500));

  const all = tree(app.pid);
  console.log(`     ${all.length} processes: ${all.map((r) => r[2]).join(" ")}`);
  process.kill(app.pid);
  await wait(3000);
  const left = all.filter((r) => r[2] === "python.exe" && alive(r[0]));
  check("nothing stays after the app is killed", left.length === 0, left.join());
} catch (error) {
  check("the check itself", false, String(error).slice(0, 800));
} finally {
  app.kill();
}
process.exit(results.bad ? 1 : 0);
