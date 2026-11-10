import { expect, test } from "@playwright/test";

test("Focus runs three text questions with role fallback and speech controls", async ({ page }) => {
  await page.goto("/modes");
  await page.getByRole("button", { name: "Focus 15 min" }).click();
  await page.getByRole("button", { name: "Start selected session" }).click();
  await expect(page.getByRole("heading", { name: "Question 1 of 3", exact: true })).toBeVisible();
  await page.getByLabel("Role", { exact: true }).fill("Data analyst");
  await page.getByRole("button", { name: "Generate questions" }).click();
  await expect(page.getByRole("region", { name: "Interview questions" }).getByText(/Relate your answer to the Data analyst role/)).toBeVisible();
  await page.getByRole("button", { name: "Speak / Replay question" }).click();
  await page.getByRole("button", { name: "Pause speech" }).click();
  await page.getByRole("button", { name: "Next question", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Question 2 of 3", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Next question", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Question 3 of 3", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Next question", exact: true })).toBeDisabled();
});

test("Full Mock has six questions and a functional local follow-up", async ({ page }) => {
  await page.goto("/modes");
  await page.getByRole("button", { name: "Full Mock 30 min" }).click();
  await page.getByRole("button", { name: "Start selected session" }).click();
  await expect(page.getByRole("heading", { name: "Question 1 of 6", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Ask follow-up" }).click();
  await expect(page.getByRole("heading", { name: "Question 2 of 7", exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Interview questions" }).getByText(/concrete example to support/)).toBeVisible();
});

test("changing mode in Session creates matching stored session and resets deadline", async ({ page }) => {
  await page.goto("/session");
  await expect(page.getByRole("button", { name: "Focus 15 min" })).toBeEnabled();
  const created = page.waitForResponse((response) => response.url().endsWith("/sessions") && response.request().method() === "POST" && response.request().postDataJSON().mode === "focus_15");
  await page.getByRole("button", { name: "Focus 15 min" }).click();
  const session = await (await created).json();
  expect(session.mode).toBe("focus_15");
  await expect(page.getByRole("heading", { name: "Question 1 of 3", exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Interview questions" }).getByText(/Session time left (15:00|14:\d{2})/)).toBeVisible();
});
