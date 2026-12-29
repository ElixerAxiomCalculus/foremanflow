import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { still } from "./still";

for (const theme of ["dark", "light"])
  for (const path of ["/components", "/console", "/console/sample?at=108", "/console/sample?at=9999", "/nothing"])
    test(`no access faults on ${path} in ${theme}`, async ({ page }) => {
      await page.addInitScript((t) => localStorage.setItem("theme", t), theme);
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.goto(path);
      await page.waitForTimeout(1500);
      await still(page);
      const { violations } = await new AxeBuilder({ page }).analyze();
      expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" | ")}`)).toEqual([]);
    });

test("the chart can be read with the keyboard and as a table", async ({ page }) => {
  await page.goto("/console/sample?at=9999");
  const chart = page.getByRole("group", { name: /arrow keys/ });
  await chart.focus();
  await page.keyboard.press("ArrowRight");
  await expect(chart.getByRole("status")).toContainText("Net sales (INR crore)");
  await page.getByRole("button", { name: "Show the table" }).click();
  await expect(page.getByRole("row")).toHaveCount(42);
});

test("a stopped service is explained with the command that starts it", async ({ page }) => {
  await page.route("**/health", (route) => route.abort());
  await page.goto("/console");
  await expect(page.getByText("uv run python -m app.main")).toBeVisible();
});

test("the recording plays to its end", async ({ page }) => {
  // The clock of the page is moved, so the length of the recording does not matter.
  await page.clock.install();
  await page.goto("/console/sample");
  await expect(page.getByText("Run in progress")).toBeVisible();
  await page.clock.fastForward("10:00");
  await expect(page.getByText("Run finished")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Sales against total inputs" })).toBeVisible();
});
