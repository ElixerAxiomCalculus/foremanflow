import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { mockRun, report, RUN } from "./mock";
import { still } from "./still";

const CHARTS = ["Sales against total inputs", "Raw cost score at different sales levels", "Cost for each rupee of sales against the peer mix", "Value of each gap at the peers' practice", "Documented level of each capability", "Raw cost score beside technology maturity", "A chart this app does not know"];

test.beforeEach(async ({ page }) => {
  await mockRun(page);
  await page.goto(`/console/run/${RUN}`);
  await expect(page.getByRole("heading", { name: "Position", exact: true })).toBeVisible();
});

test("every block of a report is shown once, in the order of the service", async ({ page }) => {
  await expect(page.getByText("Benchmarks against observed peers. Not a forecast, and no statement about cause.")).toBeVisible();
  await expect(page.getByText("Synthetic data", { exact: true }).first()).toBeVisible();
  const order = [...new Set(report.blocks.map((b: { section: string }) => b.section))];
  expect(await page.locator("article section[id^=part-]").evaluateAll((all) => all.map((e) => e.id.slice(5)))).toEqual(order);
  for (const name of CHARTS) {
    const figure = page.locator("figure").filter({ has: page.getByRole("heading", { name, exact: true }) });
    await figure.scrollIntoViewIfNeeded();
    await expect(figure.locator("svg[data-chart], .vega-embed svg")).toBeVisible();
  }
  for (const b of report.blocks.filter((b: { block_type: string }) => ["table", "comparison"].includes(b.block_type))) await expect(page.getByRole("region", { name: `${b.title}, table` })).toBeAttached();
  await expect(page.getByText("No market statement, because no dated market source was found.")).toBeVisible();
  await expect(page.getByText(/news item, a market report/)).toBeVisible();
  await expect(page.getByRole("heading", { name: /^Notes \(14\)$/ })).toBeVisible();
  const notes = page.getByRole("region", { name: "Notes: Confidence" });
  await expect(notes.getByRole("listitem")).toHaveCount(3);
  await notes.getByRole("button", { name: "Show all 14" }).click();
  await expect(notes.getByRole("listitem")).toHaveCount(14);
  await still(page);
  expect((await new AxeBuilder({ page }).analyze()).violations.map((v) => v.id)).toEqual([]);
});

test("a table says how to read it, and a missing figure leads to its field", async ({ page }) => {
  await expect(page.getByRole("region", { name: "Places to look first", exact: true }).getByText("The places to look are only suggestions.")).toBeVisible();
  const notes = page.getByRole("region", { name: "Notes: Confidence" });
  await notes.getByRole("button", { name: "Show all 14" }).click();
  await expect(notes.getByText(/^Parts without a model: These parts ran/)).toBeVisible();
  await notes.getByRole("button", { name: /^Fill in: / }).click();
  const sheet = page.getByRole("dialog");
  await expect(sheet.locator('[name="equity"]')).toBeFocused();
  await sheet.getByRole("button", { name: "Close" }).click();
  await expect(sheet).toHaveCount(0);
});

test("the brief report keeps only brief blocks", async ({ page }) => {
  await page.getByRole("radio", { name: "Brief" }).click();
  await expect(page.getByRole("region", { name: "Peers in the panel" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Cost score" })).toBeVisible();
});

test("a sentence and a figure lead to their source", async ({ page }) => {
  await page.route("**/evidence/*", (r) =>
    r.fulfill({ json: { record_id: "x", record_type: "Observation", source: "synthetic-report.pdf", page: "p. 80", quote: "59.18", tier: 2, synthetic: true, record: { variable: "net_sales", values: { company: { corrected: 1.0755 } }, references: ["second"] } } }),
  );
  await page.getByRole("button", { name: /bias-corrected cost score is 1\.08/ }).first().click();
  const slip = page.getByRole("dialog");
  await expect(slip.getByText("Medium certainty")).toBeVisible();
  await slip.getByRole("button", { name: /corrected/ }).click();
  await expect(slip.getByText("synthetic-report.pdf")).toBeVisible();
  await expect(slip.getByText("“59.18”")).toBeVisible();
  await expect(slip.getByText("1.0755")).toBeVisible();
  await slip.getByRole("button", { name: "Record 1 of 1" }).click();
  await slip.getByRole("button", { name: "Back" }).click();
  await slip.getByRole("button", { name: "Back" }).click();
  await expect(slip.getByText("Medium certainty")).toBeVisible();
});

test("charts can be read by keyboard, as a table, and saved", async ({ page }) => {
  const figure = page.locator("figure").filter({ has: page.getByRole("heading", { name: "Value of each gap at the peers' practice" }) });
  await figure.getByRole("group").focus();
  await page.keyboard.press("ArrowDown");
  await expect(figure.getByRole("status")).toContainText("Range: 0.56 to 0.75");
  for (let i = 0; i < 4; i++) await page.keyboard.press("ArrowDown");
  await expect(figure.getByRole("status")).toContainText("Range: unknown");
  for (const [name, start] of [["SVG drawing", "<svg"], ["PNG picture", "\u0089PNG"]]) {
    const button = page.getByRole("button", { name });
    if (!(await button.isVisible())) await figure.getByRole("button", { name: /^Save the drawing/ }).click();
    const file = page.waitForEvent("download");
    await button.click();
    const saved = await file;
    expect(readFileSync(await saved.path(), "latin1").startsWith(start)).toBe(true);
    expect(saved.suggestedFilename()).toMatch(/^value-of-each-gap/);
  }
  await page.keyboard.press("Escape");
  await figure.getByRole("button", { name: "Show the table" }).click();
  await expect(figure.getByRole("table")).toContainText("power and fuel");
});

test("a claim in the chat is found and circled in the report", async ({ page }) => {
  await page.route(`**/runs/${RUN}/questions`, (r) =>
    r.fulfill({ json: { run_id: RUN, question: "Why?", sentences: [{ text: "Operating margin is on the stronger side.", claims: ["c13"] }], writer: "template", needs_new_run: false, proposal: null } }),
  );
  await page.getByRole("radio", { name: "Brief" }).click();
  await page.getByLabel("Your message").fill("Why is our margin high?");
  await page.keyboard.press("Enter");
  const chat = page.getByText("Operating margin is on the stronger side.");
  await chat.getByRole("button", { name: "Claim 13" }).click();
  await expect(page.getByRole("button", { name: /Operating margin is 42\.3%/ }).first()).toBeInViewport();
  await expect(page.locator("article .pen-stroke[stroke='var(--red)']")).toHaveCount(1);
  await page.reload();
  await expect(chat).toBeVisible();
});

test("a question that the report cannot answer gets a plain sentence and no run", async ({ page }) => {
  await page.route(`**/runs/${RUN}/questions`, (r) =>
    r.fulfill({ json: { run_id: RUN, question: "Next year?", sentences: [], writer: "template", message: "ForemanFlow does not forecast.", needs_new_run: false, proposal: null } }),
  );
  await page.getByLabel("Your message").fill("What will our sales be next year?");
  await page.keyboard.press("Enter");
  await expect(page.getByText("ForemanFlow does not forecast.")).toBeVisible();
  await expect(page.getByText("do not answer this")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Start this run" })).toHaveCount(0);
});
