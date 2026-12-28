// Opens the built app and drives its real window.
import { chromium } from "@playwright/test";
import { execFileSync, spawn } from "node:child_process";

export const wait = (ms) => new Promise((r) => setTimeout(r, ms));
export const powershell = (code) => execFileSync("powershell", ["-NoProfile", "-c", code], { encoding: "utf8", maxBuffer: 1e8 }).trim();
export const results = { bad: 0 };
export function check(name, good, more = "") {
  if (!good) results.bad++;
  console.log(`${good ? "ok  " : "FAIL"} ${name} ${more}`);
  // GitHub shows this line beside the run, also to readers without an account.
  if (!good && process.env.GITHUB_ACTIONS) console.log(`::error title=${name.replace(/[:,]/g, " ")}::${String(more || "no details").replace(/%/g, "%25").replace(/\r?\n/g, "%0A")}`);
}

/** Every process below one, as [id, parent, name]. */
export function tree(root) {
  const rows = powershell('Get-CimInstance Win32_Process | % { "$($_.ProcessId) $($_.ParentProcessId) $($_.Name)" }').split(/\r?\n/).map((l) => l.split(" "));
  const out = [];
  const add = (id) => rows.filter((r) => r[1] === String(id)).forEach((r) => (out.push(r), add(r[0])));
  add(root);
  return out;
}
export const alive = (id) => {
  try {
    process.kill(Number(id), 0);
    return true;
  } catch {
    return false;
  }
};

export async function open(exe, data, port = 9333, env = {}) {
  const begun = Date.now();
  const app = spawn(exe, [], { env: { ...process.env, FOREMANFLOW_DATA_DIR: data, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${port}`, ...env } });
  let browser;
  while (!browser && Date.now() - begun < 30_000) browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`).catch(() => wait(100).then(() => undefined));
  if (!browser) {
    const below = app.exitCode === null ? tree(app.pid).map((r) => r[2]).join(", ") : "";
    const port_ = powershell(`@(Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'" | ? { $_.CommandLine -match 'remote-debugging-port=${port}' }).Count`);
    throw new Error(`the window did not open; exit code ${app.exitCode}; below it: ${below || "nothing"}; window processes with the test port: ${port_}`);
  }
  const page = browser.contexts()[0].pages()[0] ?? (await browser.contexts()[0].waitForEvent("page"));
  const faults = [];
  page.on("console", (m) => m.type() === "error" && faults.push(m.text()));
  page.on("pageerror", (e) => faults.push(String(e)));
  const call = (command, args) => page.evaluate(([c, a]) => window.__TAURI_INTERNALS__.invoke(c, a).then((v) => ({ v }), (e) => ({ e: String(e) })), [command, args]);
  const seconds = () => `after ${((Date.now() - begun) / 1000).toFixed(1)} s`;
  /** Like a click on the cross of the window. */
  const cross = () => powershell(`(Get-Process -Id ${app.pid}).CloseMainWindow()`);
  const ended = async (ms = 15_000) => {
    for (const end = Date.now() + ms; Date.now() < end && app.exitCode === null; ) await wait(100);
    return app.exitCode;
  };
  return { app, page, faults, call, seconds, cross, ended };
}
