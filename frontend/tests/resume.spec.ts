import { expect, test } from "@playwright/test";

test("resume fallback produces five grounded questions and normal audio session", async ({ page }) => {
  await page.goto("/resume");
  await page.getByLabel("Resume text", { exact: true }).fill("Built a Python SQL reporting project.\nCreated a dashboard for a local team.");
  await page.getByLabel("Job description", { exact: true }).fill("Python SQL Docker communication skills required");
  await page.getByRole("button", { name: "Prepare resume interview" }).click();
  await expect(page.getByText("Keyword coverage is not Member A's trained match score.")).toBeVisible();
  await expect(page.getByText(/Full resume not saved/)).toBeVisible();
  await page.getByRole("button", { name: "Start Resume Interview", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Question 1 of 5", exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Interview questions" }).getByText(/Built a Python SQL reporting project/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Start recording", exact: true })).toBeEnabled();
});
