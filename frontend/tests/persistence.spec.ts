import { expect, test } from "@playwright/test";

test("recorded answer and dashboard survive refresh", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "5-minute Daily Drill", exact: true }).click();
  await page.getByRole("button", { name: "Start recording", exact: true }).click();
  await expect.poll(async () => { const [minutes, seconds] = (await page.getByLabel("Recording timer").innerText()).split(":").map(Number); return minutes * 60 + seconds; }, { timeout: 10000 }).toBeGreaterThanOrEqual(2);
  await page.getByRole("button", { name: "Stop recording" }).click();
  const uploaded = page.waitForResponse("**/answers");
  await page.getByRole("button", { name: "Submit recording", exact: true }).click();
  expect((await uploaded).status()).toBe(200);
  await page.getByRole("link", { name: "Open Feedback" }).click();
  await page.reload();
  await expect(page.getByText("Recording received · simulated feedback")).toBeVisible();
  await expect(page.getByText(/No sample transcript has been assigned/)).toBeVisible();
  await page.getByRole("navigation").getByRole("link", { name: "Dashboard", exact: true }).click();
  await page.reload();
  await expect(page.getByText("1 feedback result", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Open feedback / }).click();
  await expect(page.getByRole("heading", { name: "Feedback", exact: true })).toBeVisible();
});
