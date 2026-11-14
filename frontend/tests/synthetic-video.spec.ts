import { expect, test } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

const directory = resolve("../test_fixtures/synthetic/video");
const behaviors = ["look_camera", "look_down", "look_side", "head_turned", "upright", "slouch", "glances"];
for (const behavior of behaviors) {
  test(`SYNTHETIC ${behavior} decodes and plays; no accuracy claim`, async ({ page }) => {
    const path = resolve(directory, `synthetic_${behavior}.mp4`);
    test.skip(!existsSync(path), "Generate synthetic fixtures locally before this media test");
    await page.route("**/__test_fixture.mp4", (route) => route.fulfill({ contentType: "video/mp4", body: readFileSync(path) }));
    await page.goto("/");
    const result = await page.evaluate(async () => {
      const video = document.createElement("video"); video.muted = true; video.src = "/__test_fixture.mp4";
      document.body.append(video); await video.play();
      await new Promise<void>((resolve) => { const tick = () => video.currentTime > .1 ? resolve() : requestAnimationFrame(tick); tick(); });
      const result = { width: video.videoWidth, height: video.videoHeight, duration: video.duration, time: video.currentTime };
      video.pause(); video.remove(); return result;
    });
    expect(result).toMatchObject({ width: 640, height: 480, duration: 20 });
    expect(result.time).toBeGreaterThan(.1);
  });
}

test("test-only MP4 stream initializes MediaPipe and respects camera revocation", async ({ page }) => {
  const path = resolve(directory, "synthetic_look_camera.mp4");
  test.skip(!existsSync(path), "Generate synthetic fixtures locally");
  await page.route("**/__test_fixture.mp4", (route) => route.fulfill({ contentType: "video/mp4", body: readFileSync(path) }));
  // Fixture injection exists solely in the Playwright context, not application code.
  await page.addInitScript(() => {
    const native = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = async (constraints) => {
      if (!constraints?.video) return native(constraints);
      const video = document.createElement("video"); video.muted = true; video.loop = true; video.src = "/__test_fixture.mp4";
      await video.play();
      const stream = (video as HTMLVideoElement & { captureStream: () => MediaStream }).captureStream();
      for (const track of stream.getTracks()) track.addEventListener("ended", () => { video.pause(); video.remove(); });
      return stream;
    };
  });
  await page.goto("/modes");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Start selected session" }).click();
  await expect(page.getByLabel("Local camera preview")).toBeVisible();
  await expect(page.getByText("Look at the camera and sit upright for 3 seconds to calibrate.", { exact: true })).toBeVisible({ timeout: 30000 });
  // A cartoon is not an accuracy sample and is not expected to calibrate.
  await page.getByRole("checkbox", { name: "Camera for this session", exact: true }).uncheck();
  await expect(page.getByLabel("Local camera preview")).toHaveCount(0);
});
