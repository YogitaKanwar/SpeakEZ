import { expect, test } from "@playwright/test";

test("seeded demo is persistent, filtered and separate from own recordings", async ({ page }) => {
  test.setTimeout(60000);
  await page.goto("/dashboard");
  await expect(page.getByText(/No saved results yet/)).toBeVisible();
  await page.getByRole("button", { name: "Load 12-session demo" }).click();
  await expect(page.getByText("12 feedback results", { exact: true })).toBeVisible();
  await expect(page.getByRole("img", { name: "Persisted score trends" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Persisted skill ratings" })).toBeVisible();
  await page.getByLabel("Camera filter").selectOption("off");
  await expect(page.getByText("6 feedback results", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Open feedback / }).first().click();
  await expect(page.getByRole("heading", { name: "Feedback", exact: true })).toBeVisible();
  await page.getByRole("navigation").getByRole("link", { name: "Dashboard", exact: true }).click();
  await expect(page.getByText(/No saved results yet/)).toBeVisible();
  await page.getByRole("button", { name: "Load 12-session demo" }).click();
  await expect(page.getByText("12 feedback results", { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 375, height: 900 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: test.info().outputPath("dashboard-mobile.png"), fullPage: true });
  await page.reload();
  await expect(page.getByText(/No saved results yet/)).toBeVisible();
  await page.getByLabel("Data view", { exact: true }).selectOption("demo");
  await expect(page.getByText("12 feedback results", { exact: true })).toBeVisible();
});
