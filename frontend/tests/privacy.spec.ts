import { expect, test } from "@playwright/test";

test("Delete my data removes persisted records and rotates the browser identity", async ({ page }) => {
  await page.goto("/session");
  await page.getByRole("button", { name: "Try a sample answer" }).click();
  await expect(page.getByRole("region", { name: "Answer feedback" })).toBeVisible();
  const previous = await page.evaluate(() => ({ user: localStorage.getItem("speakez-user"), token: localStorage.getItem("speakez-token") }));
  expect(previous.token).toBeTruthy();
  await page.getByRole("navigation").getByRole("link", { name: "Privacy", exact: true }).click();
  const deletion = page.waitForResponse((response) => response.url().endsWith("/me/data") && response.request().method() === "DELETE");
  await page.getByRole("button", { name: "Delete my data", exact: true }).click();
  expect((await deletion).status()).toBe(200);
  await expect(page.getByRole("status")).toContainText("have been deleted");
  await page.getByRole("navigation").getByRole("link", { name: "Dashboard", exact: true }).click();
  await expect(page.getByText(/No saved results yet/)).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("speakez-user"))).not.toBe(previous.user);
});
