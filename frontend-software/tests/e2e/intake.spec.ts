import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { still } from "./still";

const NAME = () => `Invented Rollers ${Date.now()}`;

async function newCompany(page: Page, first: string, name: string, business = "goods") {
  await page.goto("/console");
  await page.getByLabel("Your message").fill(first);
  await page.keyboard.press("Enter");
  const more = page.getByRole("button", { name: "A new company" });
  await expect(more.or(page.getByLabel("Name of the company"))).toBeVisible();
  if (await more.isVisible()) await more.click();
  await page.getByLabel("Name of the company").fill(name);
  await page.getByLabel("What does it sell?").selectOption(business);
  await page.getByLabel(/invented test data/).check();
  await page.getByRole("button", { name: "Save and go on" }).click();
  await expect(page.getByText(`${name} it is.`)).toBeVisible();
}

test("a synthetic company is saved with the form, with faults and warnings beside their fields", async ({ page }) => {
  const name = NAME();
  await newCompany(page, "Which cost is too high?", name);
  await expect(page.getByText("The report will answer", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open the full form" }).click();
  const sheet = page.getByRole("dialog");
  await sheet.getByLabel("Main products").fill("ball bearings, rollers");
  await sheet.getByLabel("Net sales").fill("forty");
  for (const [label, value] of [["Materials consumed", "95.5"], ["Employee cost", "10"], ["Power and fuel", "4"], ["Net fixed assets", "30"]]) await sheet.getByLabel(label).fill(value);
  await sheet.getByRole("button", { name: "Save the company" }).click();
  await expect(sheet.getByText("write a number such as 43.43")).toBeVisible();
  await sheet.getByLabel("Net sales").fill("100");
  await sheet.getByRole("button", { name: "Save the company" }).click();
  await expect(sheet.getByText(/Please check: /).first()).toBeVisible();
  await sheet.getByRole("button", { name: "Close" }).click();
  await expect(page.getByRole("list", { name: "Needed fields" })).not.toContainText("missing");
  await page.getByRole("button", { name: "Open the full form" }).click();
  await expect(sheet.getByLabel("Net sales")).toHaveValue("100");
  await expect(sheet.getByLabel("Main products")).toHaveValue("ball bearings, rollers");
});

test("values read from a message are saved only after Confirm", async ({ page }) => {
  // The language model is replaced here, so that the answer is always the same.
  await page.route("**/chat/intake", (route) =>
    route.fulfill({
      json: {
        question: "What is your employee cost (in INR crore)?",
        next: null,
        mode: "chat",
        proposed: [{ field_id: "net_sales", label: "Net sales", quote: "sales were 43", needs_confirmation: true, value: "43", unit: null, unit_missing: true, period: "FY2024" }],
      },
    }),
  );
  await newCompany(page, "Our net sales were 43.", NAME());
  await expect(page.getByText("“sales were 43”")).toBeVisible();
  await expect(page.getByRole("list", { name: "Needed fields" }).getByText("Net sales")).toContainText("missing");
  await expect(page.getByRole("button", { name: "Confirm" })).toBeDisabled();
  await expect(page.getByLabel("Year")).toHaveValue("FY2024");
  await page.getByLabel("Unit").selectOption("INR crore");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  await expect(page.getByText("43 INR crore, FY2024")).toBeVisible();
  await expect(page.getByRole("list", { name: "Needed fields" }).getByText("Net sales")).not.toContainText("missing");
});

test("a file is sent, and a wrong one is refused in the service's words", async ({ page }) => {
  await page.goto("/console/files");
  await page.getByRole("button", { name: "Add a file" }).click();
  const sheet = page.getByRole("dialog");
  await sheet.getByLabel("File", { exact: false }).first().setInputFiles({ name: "notes.exe", mimeType: "application/octet-stream", buffer: Buffer.from("MZ not a report") });
  await sheet.getByLabel("What is it?").selectOption("panel_template");
  await expect(sheet.getByRole("button", { name: "Send the file" })).toBeDisabled();
  await sheet.getByLabel("Peer group").selectOption("new");
  await sheet.getByLabel("Name of the new group").fill(`Invented group ${Date.now()}`);
  await sheet.getByLabel(/invented test data/).check();
  await sheet.getByRole("button", { name: "Send the file" }).click();
  await expect(sheet.getByRole("alert")).toContainText("Error:");
  await sheet.getByLabel("File", { exact: false }).first().setInputFiles({ name: "wrong.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n1,2\n") });
  await sheet.getByRole("button", { name: "Send the file" }).click();
  await expect(page.getByText("wrong.csv")).toBeVisible();
  await expect(page.getByText(/Missing columns/).first()).toBeVisible();
});

test("a software company sees no factory fields, live counters, and a question before unsaved values are lost", async ({ page }) => {
  await newCompany(page, "Which cost is too high?", NAME(), "services");
  await page.getByRole("button", { name: "Open the full form" }).click();
  const sheet = page.getByRole("dialog");
  const workforce = sheet.getByRole("button", { name: /^Workforce/ });
  await expect(workforce).toContainText("0/");
  await workforce.click();
  await sheet.getByLabel("Employees", { exact: false }).first().fill("210");
  await expect(workforce).toContainText("1/");
  for (const gone of ["Units sold", "Shifts", "Machine age", "Steel", "Rejection"]) await expect(sheet.getByLabel(gone)).toHaveCount(0);
  await page.keyboard.press("Escape");
  const ask = page.getByRole("alertdialog");
  await expect(ask).toContainText("not saved");
  await ask.getByRole("button", { name: "Go on editing" }).click();
  await expect(sheet.getByLabel("Employees", { exact: false }).first()).toHaveValue("210");
  await page.keyboard.press("Escape");
  await ask.getByRole("button", { name: "Close without saving" }).click();
  await expect(sheet).toHaveCount(0);
});

test("the demo loads and is ready to start", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/console");
  await page.getByRole("button", { name: "Try the synthetic demo" }).click();
  await expect(page.getByText("The synthetic company and its peers are ready.")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("button", { name: "Start analysis" })).toBeEnabled();
  await expect(page.getByRole("button", { name: "Start analysis" })).toBeInViewport();
  await expect(page.getByRole("switch")).toBeChecked();
});

test("the console views have no access faults", async ({ page }) => {
  const check = async () => {
    await still(page);
    expect((await new AxeBuilder({ page }).analyze()).violations.map((v) => v.id)).toEqual([]);
  };
  await page.goto("/console/files");
  await expect(page.getByRole("heading", { name: "Files" })).toBeVisible();
  await check();
  await page.goto("/console");
  for (const name of ["History", "Settings"]) {
    await page.getByRole("button", { name }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.waitForTimeout(400);
    await check();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();
  }
  await page.keyboard.press("Control+k");
  await expect(page.getByPlaceholder("What do you want to do?")).toBeVisible();
  await page.waitForTimeout(400);
  await check();
});
