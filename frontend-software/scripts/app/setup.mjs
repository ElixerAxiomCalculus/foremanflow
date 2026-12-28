// The first start with real downloads, a cut connection and a kill in the middle. Usage: node scripts/app/setup.mjs <exe> <new empty data folder>
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import { connect } from "node:net";
import { join } from "node:path";
import { alive, check, open, results, tree, wait } from "./window.mjs";

const [exe, data] = process.argv.slice(2);
if (existsSync(data) && readdirSync(data).length) throw new Error("the data folder must be new");

// A connection that can be cut.
const sockets = new Set();
let up = true;
const line = createServer().on("connect", (request, client) => {
  client.on("error", () => {});
  if (!up) return client.destroy();
  const [host, port] = request.url.split(":");
  const far = connect(Number(port), host, () => (client.write("HTTP/1.1 200 OK\r\n\r\n"), far.pipe(client), client.pipe(far)));
  far.on("error", () => client.destroy());
  for (const s of [far, client]) sockets.add(s);
});
await new Promise((r) => line.listen(0, "127.0.0.1", r));
const cut = () => {
  up = false;
  for (const s of sockets) s.destroy();
  sockets.clear();
};
const env = { HTTPS_PROXY: `http://127.0.0.1:${line.address().port}` };
const part = async (call) => (await call("setup_state")).v.parts[0];
const until = async (call, good, ms) => {
  for (const end = Date.now() + ms; Date.now() < end; await wait(300)) if (good(await part(call))) return true;
  return false;
};
const press = (page, name) => page.getByRole("button", { name, exact: true }).click();
let app;
try {
  let w = await open(exe, data, 9335, env);
  app = w.app;
  await press(w.page, "Begin");
  await press(w.page, "Go on");
  await w.page.getByLabel("Contact name").fill("Synthetic Person");
  await w.page.getByLabel("Contact email").fill("person@example.com");
  await press(w.page, "Go on");
  await w.page.getByRole("radio", { name: /^Basic/ }).click();
  const pc = (await w.call("computer")).v;
  check("the computer is read", pc.memory_gb > 1 && pc.cores > 0 && pc.free_gb > 0, `suggests ${pc.suggested}`);
  if (process.env.SHOTS) await w.page.screenshot({ path: join(process.env.SHOTS, "computer.png") });
  await press(w.page, "Fetch the parts");
  check("the download moves", await until(w.call, (p) => p?.done > 80e6, 120_000));
  cut();
  check("a cut connection stops it with a reason", await until(w.call, (p) => p.step === "failed", 180_000), (await part(w.call)).note);
  if (process.env.SHOTS) await w.page.screenshot({ path: join(process.env.SHOTS, "lost.png") });
  up = true;
  await press(w.page, "Go on with the download");
  check("it goes on when the connection is back", await until(w.call, (p) => p.step === "loading", 5000));
  await wait(3000);
  const below = tree(app.pid);
  check("uv works below the app", below.some((r) => r[2] === "uv.exe"));
  process.kill(app.pid);
  await wait(2000);
  check("a killed app leaves no download behind", !below.some((r) => r[2] === "uv.exe" && alive(r[0])));

  w = await open(exe, data, 9335, env);
  app = w.app;
  await w.page.getByText("Step 5 of 7").waitFor();
  check("after a restart it goes on by itself", await until(w.call, (p) => p?.step === "loading", 10_000));
  await w.page.getByText("Every part is here").waitFor({ timeout: 600_000 });
  check("the part is checked", (await part(w.call)).step === "checked", w.seconds());
  await press(w.page, "Go on");
  await w.page.getByRole("heading", { name: "OpenAlex" }).waitFor({ timeout: 90_000 });
  const contact = () => { try { return readFileSync(join(data, "user", ".env"), "utf8").includes("person@example.com"); } catch { return false; } };
  for (let i = 0; i < 20 && !contact(); i++) await wait(300);
  await wait(500);
  check("the contact is in the key file and not in the settings of the window", contact() && !readFileSync(join(data, "user", "app.json"), "utf8").includes("person@example.com"));
  await press(w.page, "Go on");
  await press(w.page, "Run the example");
  await w.page.getByRole("button", { name: "Start analysis" }).waitFor({ timeout: 60_000 });
  check("the example is ready", true, w.seconds());
  const text = (await w.call("report_text")).v;
  check("a problem report names nobody", text.includes("ForemanFlow") && !/Synthetic Person|person@example|Users\\/i.test(text));
  check("no page errors", w.faults.length === 0, w.faults.join("\n").slice(0, 800));
  w.cross();
  check("it closes", (await w.ended()) === 0);
} catch (error) {
  check("the check itself", false, String(error).slice(0, 800));
} finally {
  app?.kill();
}
process.exit(results.bad ? 1 : 0);
