import { expect, test } from "@playwright/test";

test("adaptive question text and metadata reach the recorder and saved answer unchanged", async ({ page }) => {
  const decision = { next_skill: "structure", difficulty: 4,
    question_text: "Explain this exact trade-off: latency versus reliability?",
    reason: "Selected by Member A.", source: "member_a_adaptive", rating_source: "measured" };
  await page.route("**/next-drill", (route) => route.fulfill({ json: decision }));
  await page.goto("/");
  await page.getByRole("button", { name: "5-minute Daily Drill", exact: true }).click();
  await expect(page.getByRole("region", { name: "Interview questions" }).getByText(decision.question_text, { exact: true })).toBeVisible();
  await expect(page.getByText(decision.question_text, { exact: true })).toHaveCount(2);
  await page.getByRole("button", { name: "Start recording", exact: true }).click();
  await expect.poll(async () => {
    const [minutes, seconds] = (await page.getByLabel("Recording timer").innerText()).split(":").map(Number);
    return minutes * 60 + seconds;
  }).toBeGreaterThanOrEqual(2);
  await page.getByRole("button", { name: "Stop recording" }).click();
  const uploaded = page.waitForResponse("**/answers");
  await page.getByRole("button", { name: "Submit recording", exact: true }).click();
  const result = await uploaded;
  expect(result.status()).toBe(200);
  expect(await result.json()).toMatchObject({ question_text: decision.question_text,
    target_skill: decision.next_skill, difficulty: decision.difficulty });
});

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
