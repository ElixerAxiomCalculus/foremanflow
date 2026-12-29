// Puts the synthetic demo into the backend; --run also starts a run, --record saves it for tests.
import { readFileSync, writeFileSync } from "node:fs";

const base = process.env.VITE_API_BASE ?? "http://127.0.0.1:8000";
const token = process.env.API_TOKEN;
const head = token ? { Authorization: `Bearer ${token}` } : {};
const demo = (name) => readFileSync(new URL(`../src/console/synthetic/${name}`, import.meta.url));

async function call(path, options = {}) {
  const reply = await fetch(base + path, { ...options, headers: { ...head, ...options.headers } });
  if (!reply.ok) throw new Error(`${options.method ?? "GET"} ${path}: ${reply.status} ${await reply.text()}`);
  return reply;
}
const get = async (path) => (await call(path)).json();
const post = async (path, body) =>
  (
    await call(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
  ).json();

async function upload(name, type, fields) {
  const form = new FormData();
  form.append("file", new Blob([demo(name)], { type }), name);
  for (const [key, value] of Object.entries(fields)) form.append(key, value);
  return (await call("/imports", { method: "POST", body: form })).json();
}

const { group_id } = await post("/peer-groups", { name: "Synthetic bearing example", synthetic: true });
const panel = await upload("synthetic-panel.csv", "text/csv", { kind: "panel_template", group_id });
console.log(`panel: ${panel.status}, ${panel.records} records`);
for (const [file, firm] of [["", "03"], ["-05", "05"], ["-09", "09"]])
  await upload(`synthetic-leaflet${file}.pdf`, "application/pdf", { kind: "investor_presentation", firm: `Synthetic Firm ${firm}`, group_id });
const { company_id } = await post("/companies", { ...JSON.parse(demo("company.json")), synthetic: true, group_id });
console.log(`company: ${company_id}`);

if (process.argv.includes("--run") || process.argv.includes("--record")) {
  const { run_id } = await post("/runs", { company_id, offline: true, question: "Which cost gap is the largest?" });
  console.log(`run: ${run_id}`);
  const gates = {};
  let state = await get(`/runs/${run_id}`);
  while (!["finished", "failed", "cancelled", "rejected"].includes(state.status)) {
    const gate = state.pending_approval?.gate;
    if (gate) {
      gates[gate] = state.pending_approval;
      await post(`/runs/${run_id}/approvals/${gate}`, { decision: "approve", note: "Synthetic demo" });
    }
    await new Promise((wake) => setTimeout(wake, 300));
    state = await get(`/runs/${run_id}`);
  }
  console.log(`ended: ${state.status}`);
  if (process.argv.includes("--record")) {
    const text = await (await call(`/runs/${run_id}/events`)).text();
    const saved = { gates, agents: await get("/agents"), report: await get(`/runs/${run_id}/report`) };
    const folder = new URL("../tests/fixtures/", import.meta.url);
    writeFileSync(new URL("events.txt", folder), text);
    writeFileSync(new URL("run.json", folder), JSON.stringify(saved));
    console.log("recorded");
  }
}
