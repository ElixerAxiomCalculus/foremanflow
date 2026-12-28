import { expect, test } from "@playwright/test";

test("load the synthetic demo once, and keep one run for the history", async ({ page }) => {
  await page.goto("/console");
  await page.getByRole("button", { name: "Try the synthetic demo" }).click();
  await expect(page.getByRole("button", { name: "Start analysis" })).toBeEnabled({ timeout: 40_000 });
  await page.getByRole("button", { name: "Start analysis" }).click();
  await expect(page).toHaveURL(/console\/run\//);
  await page.getByRole("button", { name: "Stop the run" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Stop the run" }).click();
  await expect(page.getByText("The run was stopped", { exact: true })).toBeVisible();
});
