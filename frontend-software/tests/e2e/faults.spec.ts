import { expect, test } from "@playwright/test";
import { mockRun, RUN } from "./mock";

test("a missing and a wrong token are told apart, and no token is stored", async ({ page }) => {
  await page.route("**/imports*", async (route) => {
    if (route.request().method() === "OPTIONS" || route.request().headers().authorization === "Bearer invented-right") return route.fulfill({ json: { imports: [], total: 0 } });
    return route.fulfill({ status: 401, json: { code: "unauthorised", message: "a valid token is needed", details: null, request_id: "x" } });
  });
  await page.goto("/console/files");
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("The service needs an access token.");
  await alert.getByLabel("Access token").fill("invented-wrong");
  await alert.getByRole("button", { name: "Use this token" }).click();
  await expect(alert).toContainText("did not accept this access token");
  await alert.getByLabel("Access token").fill("invented-right");
  await alert.getByRole("button", { name: "Use this token" }).click();
  await expect(page.getByText("No files yet")).toBeVisible();
  const kept = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }, location.href, document.cookie]));
  expect(kept).not.toContain("invented");
});

test("a failed run gives its reason and a way on", async ({ page }) => {
  await mockRun(page);
  const at = "2026-12-28T10:00:00Z";
  const events = [
    { kind: "run", step: 0, agent_id: null, status: "started", created_at: at },
    { kind: "step", step: 1, agent_id: null, status: "started", created_at: at },
    { kind: "run", step: 1, agent_id: null, status: "failed", created_at: at },
  ];
  await page.route(`**/runs/${RUN}`, (r) => r.fulfill({ json: { run_id: RUN, company_id: "c1", status: "failed", step: 1, step_name: "Intake", pending_approval: null, usage: {}, message: "synthetic fault" } }));
  await page.route(`**/runs/${RUN}/events`, (r) => r.fulfill({ contentType: "text/event-stream", body: `${events.map((e, i) => `id: ${i + 1}\nevent: ${e.kind}\ndata: ${JSON.stringify(e)}\n\n`).join("")}event: end\ndata: {"status": "failed"}\n\n` }));
  await page.goto(`/console/run/${RUN}`);
  await expect(page.getByText("The run failed")).toBeVisible();
  await expect(page.getByText("Error: synthetic fault")).toBeVisible();
  await expect(page.getByRole("button", { name: "Prepare a new run" })).toBeVisible();
});

test("a service that stops during a run is explained, and the run goes on when it is back", async ({ page }) => {
  await mockRun(page);
  let off = true;
  await page.route(`**/runs/${RUN}/events`, (r) => (off ? r.abort() : r.fallback()));
  await page.goto(`/console/run/${RUN}`);
  await expect(page.getByRole("alert").or(page.getByText(/connection/i)).first()).toBeVisible({ timeout: 30_000 });
  off = false;
  await expect(page.getByText("Run finished")).toBeVisible({ timeout: 40_000 });
});
