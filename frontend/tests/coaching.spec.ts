import { expect, test } from "@playwright/test";

test("same-question retry uploads a linked answer and displays honest zero mock deltas", async ({ page }) => {
  await page.goto("/");
  const decision = page.waitForResponse("**/next-drill");
  await page.getByRole("button", { name: "5-minute Daily Drill", exact: true }).click();
  expect((await decision).status()).toBe(200);
  async function recordAndSubmit() {
    await page.getByRole("button", { name: "Start recording", exact: true }).click();
    await expect.poll(async () => { const [minutes, seconds] = (await page.getByLabel("Recording timer").innerText()).split(":").map(Number); return minutes * 60 + seconds; }, { timeout: 10000 }).toBeGreaterThanOrEqual(2);
    await page.getByRole("button", { name: "Stop recording" }).click();
    const upload = page.waitForResponse("**/answers");
    await page.getByRole("button", { name: "Submit recording", exact: true }).click();
    return (await upload).json();
  }
  const before = await recordAndSubmit();
  await page.getByRole("button", { name: "Try Again · same question", exact: true }).click();
  const after = await recordAndSubmit();
  expect(after.question_text).toBe(before.question_text);
  expect(after.answer_id).not.toBe(before.answer_id);
  await expect(page.getByRole("heading", { name: "Before / After", exact: true })).toBeVisible();
  await expect(page.getByText(/cannot establish an improvement in your voice/)).toBeVisible();
});
