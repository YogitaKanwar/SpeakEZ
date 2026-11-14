import { expect, test } from "@playwright/test";

test("real MediaPipe runtime initializes with local preview; camera can be revoked", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", (request) => { if (request.method() === "POST") requests.push(request.url()); });
  await page.goto("/modes");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Start selected session" }).click();
  await expect(page.getByLabel("Local camera preview")).toBeVisible();
  await expect(page.getByText("Look at the camera and sit upright for 3 seconds to calibrate.", { exact: true })).toBeVisible({ timeout: 30000 });
  expect(requests.filter((url) => !["/identity", "/sessions", "/interview/questions", "/next-drill"].some((path) => url.endsWith(path)))).toEqual([]);
  await page.getByRole("checkbox", { name: "Camera for this session", exact: true }).uncheck();
  await expect(page.getByLabel("Local camera preview")).toHaveCount(0);
});

test("aggregate bounds, classifier schema and one-row-per-second Capture CSV", async ({ page }) => {
  await page.goto("/capture");
  const result = await page.evaluate(async () => {
    // Synthetic numeric features exercise rules; they do not replace camera inference.
    const source = await import("/src/vision.ts");
    const neutral = { gaze_x: 0, gaze_y: 0, yaw: 0, pitch: 0, roll: 0, shoulder_tilt: 0, torso_lean: 0, face_x: .5, face_y: .5, face_visible: 1, pose_visible: 1 };
    const rows = Array.from({ length: 30 }, (_, index) => ({ ...neutral, time_sec: index / 10, gaze_x: index >= 10 ? 1 : 0, torso_lean: index >= 20 ? 1 : 0 }));
    let rejected = false;
    try { source.parseClassifier({ version: 1, kind: "thresholds", gaze: NaN }); } catch { rejected = true; }
    return { metrics: source.aggregate(rows, neutral, 3, source.defaults), off: source.cameraOff(), csv: source.captureCsv(rows, "look_side"), rejected };
  });
  expect(result.metrics.enabled).toBe(true);
  expect(result.metrics.gaze_ratio).toBeCloseTo(1 / 3);
  expect(result.metrics.away_events).toEqual([{ start: 1, end: 3 }]);
  expect(result.metrics.slouch_events).toEqual([{ start: 2, end: 3 }]);
  expect(result.off.gaze_ratio).toBeNull();
  expect(result.csv.split("\n")).toHaveLength(4);
  expect(result.rejected).toBe(true);
});
