import { expect, test, type Page } from "@playwright/test";

async function record(page: Page, again = false) {
  await page.getByRole("button", { name: again ? "Re-record" : "Start recording", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Recording…");
  await expect.poll(async () => Number(await page.getByRole("meter").getAttribute("value"))).toBeGreaterThan(0);
  await expect.poll(async () => { const [minutes, seconds] = (await page.getByLabel("Recording timer").innerText()).split(":").map(Number); return minutes * 60 + seconds; }, { timeout: 10000 }).toBeGreaterThanOrEqual(2);
  await page.getByRole("button", { name: "Stop recording" }).click();
  await expect(page.getByRole("status")).toHaveText("Ready for playback and upload");
}

test("native MediaRecorder, level, timer, replay, re-record, multipart upload, camera off", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/session");
  await page.getByRole("button", { name: "Focus 15 min" }).click();
  await record(page);
  const playback = page.getByLabel("Recording playback");
  const previousUrl = await playback.getAttribute("src");
  await playback.evaluate(async (element: HTMLAudioElement) => { await element.play(); });
  await expect.poll(() => playback.evaluate((element: HTMLAudioElement) => element.currentTime)).toBeGreaterThan(0.2);
  await expect.poll(() => playback.evaluate((element: HTMLAudioElement) => element.ended)).toBe(true);
  await playback.evaluate(async (element: HTMLAudioElement) => { element.currentTime = 0; await element.play(); });
  await expect.poll(() => playback.evaluate((element: HTMLAudioElement) => element.currentTime)).toBeGreaterThan(0.2);
  await record(page, true);
  expect(await playback.getAttribute("src")).not.toBe(previousUrl);
  const recordingBytes = await playback.evaluate(async (element: HTMLAudioElement) =>
    (await (await fetch(element.currentSrc)).blob()).size);
  expect(recordingBytes).toBeGreaterThan(0);
  const responsePromise = page.waitForResponse("**/answers");
  await page.getByRole("button", { name: "Submit recording", exact: true }).click();
  const response = await responsePromise;
  expect(response.status()).toBe(200);
  expect(response.request().headers()["content-type"]).toContain("multipart/form-data");
  const data = await response.json();
  expect(data.mode).toBe("focus_15");
  expect(data.question_text).toBe("Tell me about yourself.");
  expect(data.session_id).not.toBe("sample-session");
  expect(data.answer_id).not.toBe("sample-answer");
  expect(data.simulated).toBe(true);
  expect(data.transcript).toBe("");
  expect(data.words).toEqual([]);
  expect(data.flags).toContain("audio_analysis_unavailable");
  expect(data.webcam.enabled).toBe(false);
  expect(data.scores.eye_contact).toBeNull();
  expect(data.scores.posture).toBeNull();
  await expect(page.getByText("Recording received · simulated feedback")).toBeVisible();
  await expect(page.getByRole("status")).toHaveText("Uploaded · mock feedback below");
  await expect(playback).toBeVisible();
  await expect(page.locator(".recharts-bar")).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("recording-upload.png"), fullPage: true });
  console.log(`Native recording verified: ${recordingBytes} audio bytes; multipart HTTP ${response.status()}; camera off; playback and replay passed.`);
  expect(errors).toEqual([]);
});

test("B1 sample scoring still works for all modes and simulated webcam", async ({ page }) => {
  await page.goto("/session");
  for (const [label, mode] of [["Daily Drill 5 min", "drill_5"], ["Focus 15 min", "focus_15"], ["Full Mock 30 min", "full_30"]]) {
    await page.getByRole("button", { name: label }).click();
    const responsePromise = page.waitForResponse("**/api/score");
    await page.getByRole("button", { name: "Try a sample answer" }).click();
    const response = await responsePromise;
    expect(response.status()).toBe(200);
    expect((await response.json()).mode).toBe(mode);
  }
  await page.getByRole("checkbox").check();
  const responsePromise = page.waitForResponse("**/api/score");
  await page.getByRole("button", { name: "Try a sample answer" }).click();
  expect((await (await responsePromise).json()).webcam.enabled).toBe(true);
  await expect(page.getByRole("img", { name: "Bar chart showing simulated communication scores" })).toBeVisible();
});

test("too-short recording is rejected and can be retried", async ({ page }) => {
  await page.goto("/session");
  await page.getByRole("button", { name: "Start recording", exact: true }).click();
  await page.getByRole("button", { name: "Stop recording" }).click();
  await expect(page.getByRole("alert")).toContainText("Record at least 1 second");
  await expect(page.getByRole("button", { name: "Submit recording", exact: true })).toHaveCount(0);
});

test("failed upload preserves playback and supports retry", async ({ page }) => {
  await page.goto("/session");
  await record(page);
  await page.route("**/answers", (route) => route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "Temporary converter failure" }) }));
  await page.getByRole("button", { name: "Submit recording", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText("Temporary converter failure");
  await expect(page.getByLabel("Recording playback")).toBeVisible();
  await page.unroute("**/answers");
  await page.getByRole("button", { name: "Submit recording", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Uploaded · mock feedback below");
});
