import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";

const read = (name: string) => JSON.parse(readFileSync(new URL(`../fixtures/${name}`, import.meta.url), "utf8"));
export const RUN = "00000000000000000000000000000001";
export const report = read("report.json");

/** A finished run whose report holds every block type; only its addresses are replaced. */
export async function mockRun(page: Page) {
  const at = "2026-12-28T10:00:00Z";
  const lines = report.blocks.map((block: unknown, i: number) => `id: ${i + 1}\nevent: block\ndata: ${JSON.stringify({ kind: "block", step: 13, agent_id: null, status: "ready", created_at: at, block })}\n\n`);
  await page.route(`**/runs/${RUN}`, (r) =>
    r.fulfill({ json: { run_id: RUN, company_id: report.company_id, status: "finished", step: 13, step_name: "Deliver and learn", pending_approval: null, usage: { calls: 0, tokens_in: 0, tokens_out: 0, seconds: 1, retries: 0 }, message: "" } }),
  );
  await page.route(`**/runs/${RUN}/events`, (r) => r.fulfill({ contentType: "text/event-stream", body: `${lines.join("")}event: end\ndata: {"status": "finished"}\n\n` }));
  await page.route(`**/runs/${RUN}/report*`, (r) => r.fulfill({ json: report }));
  await page.route(`**/companies/${report.company_id}`, (r) => r.fulfill({ json: { name: "Testbed Synthetic Bearings Pvt Ltd", stage: "operating", version: 1, synthetic: true, products: [], processes: [], markets: [], sites: [], attributes: {}, figures: [], technology: {} } }));
}
