import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { deskCalls, mockDesk, mockSources } from "./desk";
import { still } from "./still";

const clean = async (page: Page, where: string) => {
  await still(page);
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.map((v) => `${where} ${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`)).toEqual([]);
};
const next = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();

for (const theme of ["dark", "light"])
  test(`the first start goes through its seven steps in ${theme}`, async ({ page }) => {
    await mockDesk(page);
    const sent = await mockSources(page);
    await page.addInitScript((t) => localStorage.setItem("theme", t), theme);
    await page.setViewportSize({ width: 1024, height: 700 });
    await page.goto("/");
    const at = async (step: number) => {
      await expect(page.getByText(`Step ${step} of 7`)).toBeVisible();
      await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
      await clean(page, String(step));
    };
    await at(1);
    await next(page, "Begin");
    await at(2);
    await next(page, "Go on");
    await at(3);
    await page.getByLabel("Contact name").fill("Synthetic Person");
    await expect(page.getByRole("button", { name: "Go on" })).toBeDisabled();
    await page.getByLabel("Contact email").fill("person@example.com");
    await next(page, "Go on");
    await expect(page.getByRole("radio", { name: /^Full Basic/ })).toBeChecked();
    await at(4);
    await page.getByRole("radio", { name: /Full with Qwen/ }).click();
    await expect(page.getByText("without enough graphics memory")).toBeVisible();
    await page.getByRole("radio", { name: /^Basic/ }).click();
    await next(page, "Fetch the parts");
    await expect(page.getByText("Checked", { exact: true })).toBeVisible();
    await at(5);
    await next(page, "Go on");
    await expect(page.getByRole("heading", { name: "OpenAlex" })).toBeVisible();
    await expect.poll(() => sent).toEqual([{ source: "sec_edgar", body: { action: "save", values: { sec_contact_name: "Synthetic Person", sec_contact_email: "person@example.com" } } }]);
    await at(6);
    await next(page, "Go on");
    await at(7);
    await next(page, "Back");
    await expect(page.getByText("Step 6 of 7")).toBeVisible();
    await next(page, "Go on");
    await next(page, "Start with my company");
    await expect(page.getByRole("heading", { name: "What shall we measure?" })).toBeVisible();
  });

test("a lost connection and a restart in the middle do not lose the way", async ({ page }) => {
  await mockDesk(page, { prefs: { setup_step: 5, size: "full" }, failOnce: true });
  await page.goto("/");
  await expect(page.getByText("The internet connection was lost")).toBeVisible();
  await expect(page.getByRole("button", { name: "Go on", exact: true })).toBeDisabled();
  await page.getByRole("button", { name: "Go on with the download" }).click();
  await expect(page.getByText("Every part is here")).toBeVisible();
  await page.evaluate(() => sessionStorage.setItem("desk", JSON.stringify({ size: "full", setup_step: 5, setup_done: false, contact_name: "", contact_email: "", name: "", company: "" })));
  await page.reload();
  await expect(page.getByText("Step 5 of 7")).toBeVisible();
  await expect.poll(() => deskCalls(page, "setup_start")).toContainEqual({ size: "full", repair: false });
});

test("without Ollama the user decides, and can go on", async ({ page }) => {
  await mockDesk(page, { prefs: { setup_step: 5, size: "qwen" } });
  await page.goto("/");
  await expect(page.getByText("May ForemanFlow fetch its official installer")).toBeVisible();
  await clean(page, "ollama");
  await next(page, "Go on without Qwen");
  await expect(page.getByText("Step 6 of 7")).toBeVisible();
  expect(await deskCalls(page, "prefs_save")).toContainEqual({ changes: { size: "full", setup_step: 6 } });
});

const READY = { prefs: { setup_done: true, size: "full", setup_step: 7 }, service: { state: "ready", address: "http://127.0.0.1:8123", token: "", restarts: 0 } };

test("the bearing leaves with the waiting screen", async ({ page }) => {
  await mockDesk(page, { prefs: READY.prefs, service: { state: "starting" } });
  await mockSources(page);
  await page.goto("/console/settings");
  await expect(page.getByRole("heading", { name: "Starting" })).toBeVisible();
  await expect(page.locator("canvas")).toBeVisible();
  await page.evaluate(() => (window as unknown as { __TAURI_INTERNALS__: { invoke: (c: string) => unknown } }).__TAURI_INTERNALS__.invoke("service_restart"));
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await expect(page.locator("div:has(> canvas)")).toHaveCSS("opacity", "0", { timeout: 2500 });
});

for (const theme of ["dark", "light"])
  test(`settings and help are complete in ${theme}`, async ({ page }) => {
    await mockDesk(page, READY);
    const sent = await mockSources(page, { epo_ops: { status: "waiting", waiting_since: "2026-12-01T10:00:00Z" } });
    await page.addInitScript((t) => localStorage.setItem("theme", t), theme);
    await page.setViewportSize({ width: 1024, height: 700 });
    await page.goto("/console/settings");
    await expect(page.getByText(/You asked for this account \d+ days ago/)).toBeVisible();
    await page.getByRole("button", { name: "Set up OpenAlex" }).click();
    await page.getByLabel("Key", { exact: true }).fill("synthetic-key");
    await next(page, "Save");
    await expect(page.getByText("Saved. Now test it.")).toBeVisible();
    await expect(page.getByLabel("Key", { exact: true })).toHaveValue("");
    await next(page, "Test");
    await expect(page.getByText("did not accept this key")).toBeVisible();
    await page.getByLabel("Your limit in USD a day").fill("5");
    await next(page, "Save the limit");
    await expect(page.getByText("The new limit is used at once.")).toBeVisible();
    expect(sent.at(-1)).toEqual({ source: "openalex", body: { action: "save", values: {}, limit: 5 } });
    await expect(page.getByText("This data is not encrypted")).toBeVisible();
    await clean(page, "settings");
    await next(page, "Delete everything");
    await expect(page.getByRole("alertdialog")).toContainText("go for good");
    await next(page, "Go back");
    expect(await deskCalls(page, "data_delete")).toEqual([]);
    await page.getByRole("link", { name: "Help" }).click();
    await next(page, "Create a problem report");
    await expect(page.getByRole("textbox", { name: "Problem report" })).toHaveValue(/ForemanFlow 1\.0\.0/);
    await clean(page, "help");
    await next(page, "Save the file");
    await expect(page.getByText("Nothing was sent.")).toBeVisible();
  });

const NEWS = { state: "ready", version: "1.1.0", size: 5.2e7, done: 5.2e7, releases: [{ version: "1.1.0", date: null, summary: "A synthetic version for this test.", added: ["A synthetic entry."], changed: [], fixed: [] }, { version: "1.0.0", date: null, summary: "Known already.", added: [], changed: [], fixed: [] }] };

for (const theme of ["dark", "light"])
  test(`an update is offered quietly in ${theme}`, async ({ page }) => {
    await mockDesk(page, { ...READY, news: NEWS });
    await page.addInitScript((t) => localStorage.setItem("theme", t), theme);
    await page.goto("/console");
    await page.getByRole("link", { name: "Updates, a new version is here" }).click();
    await expect(page.getByText("A synthetic entry.")).toBeVisible();
    await expect(page.getByText("Known already.")).toHaveCount(0);
    await clean(page, "updates");
    await next(page, "Tonight when I close ForemanFlow");
    await expect(page.getByRole("button", { name: "It updates when you close ForemanFlow" })).toBeVisible();
    await next(page, "Skip this version");
    await expect(page.getByRole("heading", { name: "This is version 1.0.0" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Updates", exact: true })).toBeVisible();
  });

test("the way back is said on every page", async ({ page }) => {
  await mockDesk(page, { ...READY, about: { version: "1.1.0", old: "1.0.0" } });
  await page.goto("/console");
  await expect(page.getByText("Version 1.1.0 did not start here")).toBeVisible();
  await page.getByRole("link", { name: "Updates" }).click();
  await page.getByRole("button", { name: "Try version 1.1.0 again" }).click();
  await expect.poll(() => deskCalls(page, "back_leave")).toHaveLength(1);
});

test("after an update the news are one click away", async ({ page }) => {
  await mockDesk(page, { ...READY, prefs: { ...READY.prefs, seen_version: "0.9.0" } });
  await page.goto("/console");
  await expect(page.getByText("ForemanFlow is now version 1.0.0.")).toBeVisible();
  await page.getByRole("button", { name: "What's new" }).click();
  await expect(page.getByRole("heading", { name: "What's new in 1.0.0" })).toBeVisible();
});
