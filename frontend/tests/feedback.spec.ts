import { expect, test } from "@playwright/test";

test("native recording replays on Feedback and explicit simulated fixture markers seek", async ({ page }) => {
  await page.goto("/session");
  await page.getByRole("button", { name: "Start recording", exact: true }).click();
  await expect.poll(async () => { const [minutes, seconds] = (await page.getByLabel("Recording timer").innerText()).split(":").map(Number); return minutes * 60 + seconds; }, { timeout: 10000 }).toBeGreaterThanOrEqual(2);
  await page.getByRole("button", { name: "Stop recording" }).click();
  await page.route("**/answers", async (route) => {
    const response = await route.fetch();
    const result = await response.json();
    // UI-only simulated evidence fixture; no real inference or production transcript substitution.
    result.transcript = "Um, example.";
    result.words = [{ word: "Um,", start: .2, end: .4 }, { word: "example.", start: 1.4, end: 1.8 }];
    result.filler_events = [{ word: "Um,", start: .2, end: .4 }];
    result.pause_events = [{ start: .4, end: 1.4 }];
    result.flags = ["simulated_ui_fixture"];
    result.explanations = [{ feature: "filler", direction: "down", impact: .2, text: "Simulated fixture evidence.", timestamp: .2 }];
    await route.fulfill({ response, json: result });
  });
  await page.getByRole("button", { name: "Submit recording", exact: true }).click();
  const marker = page.getByRole("button", { name: "Filler at 0.20 seconds", exact: true });
  await expect(marker).toBeEnabled();
  await marker.click();
  await expect.poll(() => page.getByLabel("Feedback replay").evaluate((element: HTMLAudioElement) => element.currentTime)).toBeGreaterThanOrEqual(.19);
  await expect(page.locator("mark")).toHaveText("Um,");
  await expect(page.getByText(/Simulated speech scores/)).toBeVisible();
  await expect(page.getByText(/Simulated fixture evidence/).first()).toBeVisible();
});

test("genuine saved mock recording has local replay and no fabricated speech events", async ({ page }) => {
  await page.goto("/session");
  await page.getByRole("button", { name: "Start recording", exact: true }).click();
  await expect.poll(async () => { const [minutes, seconds] = (await page.getByLabel("Recording timer").innerText()).split(":").map(Number); return minutes * 60 + seconds; }, { timeout: 10000 }).toBeGreaterThanOrEqual(2);
  await page.getByRole("button", { name: "Stop recording" }).click();
  await page.getByRole("button", { name: "Submit recording", exact: true }).click();
  await page.getByRole("link", { name: "Open Feedback", exact: true }).click();
  await expect(page.getByLabel("Feedback replay")).toBeVisible();
  await expect(page.getByText("No timestamped events are available for this answer.")).toBeVisible();
  await page.reload();
  await expect(page.getByText(/Audio is not retained after reload/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Delivery scores", exact: true })).toBeVisible();
});
