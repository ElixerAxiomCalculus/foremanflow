import { readFileSync } from "node:fs";
import { expect, type Page, test } from "@playwright/test";

// The first run after a start of the service also loads its language models.
const LONG = 120_000;
test.setTimeout(240_000);
async function begin(page: Page) {
  await page.goto("/console");
  await page.getByRole("button", { name: "Try the synthetic demo" }).click();
  await page.getByRole("button", { name: "Start analysis" }).click({ timeout: LONG });
  await expect(page).toHaveURL(/console\/run\//);
}
const gate = (page: Page, name: string) => page.getByRole("region", { name: `Approval: ${name}` });

test("a synthetic run passes all gates, with a reload in the middle", async ({ page }) => {
  await begin(page);
  const scope = gate(page, "Scope and variables");
  await expect(scope).toBeVisible({ timeout: LONG });
  await expect(page.getByRole("heading", { name: "Submitted figures" })).toBeVisible();
  await expect(page.getByText("43.43").first()).toBeVisible();
  await scope.getByLabel("Product").fill("ball bearings, synthetic");
  await scope.getByRole("button", { name: "Save changes and go on" }).click();
  const peers = gate(page, "Peers");
  await expect(peers).toBeVisible({ timeout: LONG });

  await page.reload();
  await expect(peers).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("Changed and approved: scope and variables")).toBeVisible();
  await expect(page.getByLabel("Scope", { exact: true })).toContainText("ball bearings, synthetic");
  await expect(gate(page, "Scope and variables")).toHaveCount(0);
  // Without the text check, firms with a leaflet come with the decision "review".
  await expect(peers.getByText("3 firms need your decision.")).toBeVisible();
  await expect(peers.getByRole("button", { name: "Approve these peers" })).toBeDisabled();
  for (const firm of ["03", "05", "09"]) await peers.getByRole("radiogroup", { name: `Synthetic Firm ${firm}` }).getByRole("radio", { name: "Include" }).click();
  await peers.getByRole("radio", { name: "Leave out" }).last().click();
  await expect(peers.getByText("19 of 20 firms are included.")).toBeVisible();
  await expect(peers.getByText("Synthetic bearing example")).toBeVisible();
  // Sorting and the search change only what is shown.
  await peers.getByRole("button", { name: "Firm", exact: true }).click();
  await expect(peers.getByRole("row").nth(1)).toContainText("Synthetic Firm 01");
  await expect(peers.getByRole("row").nth(1)).toContainText(/(large|medium|small).*FY20\d\d/);
  await peers.getByLabel("Find a firm").fill("firm 07");
  await expect(peers.getByRole("row")).toHaveCount(2);
  await peers.getByLabel("Find a firm").fill("");
  await expect(peers.getByText("19 of 20 firms are included.")).toBeVisible();
  await peers.getByRole("button", { name: /synthetic-report\.pdf/ }).first().click();
  await expect(page.getByRole("dialog").getByText(/“[\d.]+”/).first()).toBeVisible();
  await page.keyboard.press("Escape");
  await peers.getByRole("button", { name: "Save changes and go on" }).click();

  const final = gate(page, "Final report");
  await expect(final).toBeVisible({ timeout: LONG });
  // The whole draft can be read before the decision; export and questions are still closed.
  await expect(page.getByText("Draft", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Cost score", exact: true })).toBeVisible();
  await expect(page.locator("figure svg[data-chart]").first()).toBeVisible();
  await page.getByRole("region", { name: "Cost score", exact: true }).getByRole("button").click();
  await expect(page.getByRole("dialog").getByRole("button", { name: "Result 1" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Export" })).toHaveCount(0);
  await expect(page.getByLabel("Your message")).toHaveCount(0);
  await expect(page.getByText("You can ask questions here when the report is released.")).toBeVisible();
  await final.getByRole("button", { name: "Release the report" }).click();
  await expect(page.getByText("Run finished")).toBeVisible({ timeout: LONG });
  await expect(page.getByText("Draft", { exact: true })).toHaveCount(0);
  await page.getByLabel("Your message").fill("Why is our power cost high?");
  await page.keyboard.press("Enter");

  await expect(page.getByRole("heading", { name: "Cost score", exact: true })).toBeVisible();
  await expect(page.locator("figure svg[data-chart]").first()).toBeVisible();
  await page.getByRole("region", { name: "Cost score", exact: true }).getByRole("button").click();
  const slip = page.getByRole("dialog");
  await slip.getByRole("button", { name: "Result 1" }).click();
  await expect(slip.getByText(/computed by M16/)).toBeVisible();
  await page.keyboard.press("Escape");

  for (const [name, start] of [["PDF", "%PDF"], ["HTML", "<!"]]) {
    const button = page.getByRole("button", { name, exact: true });
    if (!(await button.isVisible())) await page.getByRole("button", { name: "Export" }).click();
    const file = page.waitForEvent("download", { timeout: 60_000 });
    await button.click();
    expect(readFileSync(await (await file).path(), "latin1").trimStart().toLowerCase().startsWith(start.toLowerCase())).toBe(true);
  }
  await page.keyboard.press("Escape");

  const chat = page.locator("[data-panel]").first();
  await expect(chat.getByRole("button", { name: /^Claim / }).first()).toBeVisible({ timeout: 60_000 });
  await expect(chat.getByText("Waiting for the report")).toHaveCount(0);
  const clock = await chat.getByText(/elapsed$/).innerText();
  await page.getByLabel("Your message").fill("What if we buy a new grinding machine?");
  await page.keyboard.press("Enter");
  await expect(chat.getByText("What if we buy a new grinding machine?")).toBeInViewport({ timeout: 60_000 });
  const old = page.url();
  await expect(chat.getByRole("button", { name: "Start this run" })).toBeVisible({ timeout: 60_000 });
  await page.reload();
  await expect(chat.getByText(clock)).toBeVisible({ timeout: 15_000 });
  await chat.getByRole("button", { name: "Start this run" }).click({ timeout: 15_000 });
  await expect(page).not.toHaveURL(old);
  await page.getByRole("button", { name: "Stop the run" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Stop the run" }).click();
  await expect(page.getByText("The run was stopped")).toBeVisible({ timeout: 15_000 });
});

test("a rejected gate ends the run after a second question", async ({ page }) => {
  await begin(page);
  const scope = gate(page, "Scope and variables");
  await scope.getByRole("button", { name: "Reject" }).click({ timeout: LONG });
  await page.getByRole("button", { name: "Go back" }).click();
  await expect(scope).toBeVisible();
  await scope.getByRole("button", { name: "Reject" }).click();
  await page.getByRole("button", { name: "Reject the run" }).click();
  await expect(page.getByText("The run ended with your rejection")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("Rejected here")).toBeVisible();
  await page.getByRole("button", { name: "Prepare a new run" }).click();
  await expect(page.getByRole("button", { name: "Start analysis" })).toBeEnabled();
});

test("a run is stopped after a question, and an unknown run is explained", async ({ page }) => {
  await begin(page);
  await expect(gate(page, "Scope and variables")).toBeVisible({ timeout: LONG });
  await page.getByRole("button", { name: "Stop the run" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Stop the run" }).click();
  await expect(page.getByText("The run was stopped")).toBeVisible({ timeout: 15_000 });
  await expect(gate(page, "Scope and variables")).toHaveCount(0);
  await page.goto("/console/run/nothing");
  await expect(page.getByText("This run does not exist")).toBeVisible();
});
