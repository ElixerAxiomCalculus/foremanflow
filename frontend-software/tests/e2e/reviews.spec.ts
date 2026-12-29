import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { still } from "./still";

const ITEM = {
  id: "r1", kind: "quality", subject: "synthetic-firm-01 FY2024 net_sales", question: "Is the stored value right?", payload: { observation_id: "569c154a4e2895b30bc7b1070f0414d8fe52dd6a", check: "jump" },
  options: ["accept", "correct", "reject"], raised_by: "M01.6", status: "open", decision: {}, company_id: "c1", run_id: null, created_at: "2026-12-28T10:00:00Z", supersedes: null, synthetic: true,
};

test("a review is corrected; a wrong value is explained", async ({ page }) => {
  let status = "open";
  await page.route("**/companies?*", (r) => r.fulfill({ json: { companies: [{ company_id: "c1", name: "Invented Reviews Ltd", stage: "operating", version: 1, synthetic: true, saved_at: ITEM.created_at }], total: 1 } }));
  await page.route("**/reviews?*", (r) => {
    const all = r.request().url().includes("status=all");
    const items = all || status === "open" ? [{ ...ITEM, status, decision: status === "open" ? {} : { correction: { value: "12.5" } } }] : [];
    return r.fulfill({ json: { open: status === "open" ? 1 : 0, items } });
  });
  await page.route("**/reviews/r1", (r) => {
    const { decision, correction } = r.request().postDataJSON();
    expect(decision).toBe("correct");
    if (correction.value !== "12.5") return r.fulfill({ status: 422, json: { code: "invalid_field", message: "the corrected value is not a number", details: null, request_id: "x" } });
    status = "corrected";
    return r.fulfill({ json: { ...ITEM, id: "r2", status } });
  });
  await page.goto("/console/reviews");
  await expect(page.getByText("One point is open.")).toBeVisible();
  await still(page);
  expect((await new AxeBuilder({ page }).analyze()).violations.map((v) => v.id)).toEqual([]);
  await page.getByRole("button", { name: "Correct" }).click();
  await page.getByLabel("Right value").fill("much");
  await page.getByRole("button", { name: "Save the correction" }).click();
  await expect(page.getByRole("alert")).toContainText("the corrected value is not a number");
  await page.getByLabel("Right value").fill("12.5");
  await page.getByRole("button", { name: "Save the correction" }).click();
  await expect(page.getByText("Nothing is open.")).toBeVisible();
  await page.getByRole("radio", { name: "All" }).click();
  await expect(page.getByText("Corrected: 12.5")).toBeVisible();
});

test("history and the command menu open a run", async ({ page }) => {
  await page.goto("/console");
  await page.getByRole("button", { name: "History" }).click();
  const run = page.getByRole("dialog").getByRole("link").first();
  await run.click();
  await expect(page).toHaveURL(/console\/run\//);
  await expect(page.getByLabel("Progress of the run")).toBeVisible();
  await page.goto("/console");
  await expect(page.getByRole("textbox").first()).toBeVisible();
  await page.keyboard.press("Control+k");
  await page.getByPlaceholder("What do you want to do?").fill("Testbed");
  await page.getByRole("option", { name: /Testbed Synthetic/ }).first().click();
  await expect(page).toHaveURL(/console\/run\//);
  await page.keyboard.press("Control+k");
  await page.getByRole("option", { name: "Reviews" }).click();
  await expect(page.getByRole("heading", { name: "Reviews" })).toBeVisible();
});
