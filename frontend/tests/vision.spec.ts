import { expect, test } from "@playwright/test";

test("calibration tolerates brief gaps, resets long gaps and never invents posture", async ({ page }) => {
  await page.goto("/capture");
  const result = await page.evaluate(async () => {
    const { Calibration } = await import("/src/calibration.ts");
    const { aggregate, defaults, gazeCalibrationIssue, extractFeatures } = await import("/src/vision.ts");
    const visible = { gaze_x: 0, gaze_y: 0, yaw: 0, pitch: 0, roll: 0, shoulder_tilt: 0, torso_lean: 0, face_x: .5, face_y: .5, face_visible: 1, pose_visible: 0 };
    const calibration = new Calibration();
    let neutral = null;
    for (let time = 0; time <= 3500; time += 100) {
      neutral = calibration.update({ ...visible, face_visible: time === 1000 ? 0 : 1 }, time, "face_visible");
    }
    const reset = new Calibration();
    reset.update(visible, 0, "face_visible"); reset.update(visible, 100, "face_visible");
    reset.update(visible, 2000, "face_visible");
    const missing = new Calibration();
    for (let time = 0; time < 5000; time += 100) missing.update(visible, time, "pose_visible");
    const rows = [0, .1, .2].map((time_sec) => ({ ...visible, time_sec }));
    const points = Array.from({ length: 478 }, () => ({ x: .5, y: .5, z: 0 }));
    for (const [a, b, top, bottom, iris] of [[33, 133, 159, 145, 468], [362, 263, 386, 374, 473]]) {
      points[a].x = .4; points[b].x = .6;
      points[top].y = .48; points[bottom].y = .52; points[iris].y = .5;
    }
    const face = { faceLandmarks: [points], facialTransformationMatrixes: [{ rows: 4, columns: 4, data: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1] }], faceBlendshapes: [] };
    const straight = gazeCalibrationIssue(face, visible);
    points[468].y = .518; points[473].y = .518;
    const down = gazeCalibrationIssue(face, visible);
    const refused = new Calibration();
    for (let time = 0; time <= 5000; time += 100) refused.update(visible, time, "face_visible", down === null);
    const downMetrics = aggregate(rows.map((row) => ({ ...row, gaze_forward: false })), neutral, 1, defaults);
    const turned = gazeCalibrationIssue(face, { ...visible, pitch: .5 });
    points[159].y = .499; points[145].y = .501;
    const closed = gazeCalibrationIssue(face, visible);
    // Feature extraction preserves the actual down-looking offsets for scoring.
    const extracted = extractFeatures(face, { landmarks: [], worldLandmarks: [] });
    return { neutral, reset: reset.progress(), missing: missing.progress(), metrics: aggregate(rows, neutral, 1, defaults),
      straight, down, turned, closed, refused: refused.progress(), downMetrics, extracted };
  });
  expect(result.neutral).not.toBeNull();
  expect(result.reset).toBe(0);
  expect(result.missing).toBe(0);
  expect(result.metrics).toMatchObject({ enabled: true, gaze_ratio: 1, posture_score: null, slouch_events: null });
  expect(result.straight).toBeNull();
  expect(result.down).toContain("camera lens");
  expect(result.turned).toContain("Raise your head");
  expect(result.closed).toContain("eyes open");
  expect(result.refused).toBe(0);
  expect(result.downMetrics.gaze_ratio).toBe(0);
  expect(result.extracted.gaze_y).toBeGreaterThan(0);
});

test("camera calibrates gaze with cropped hips, adds posture when visible and can recalibrate", async ({ page }) => {
  // Deterministic landmark outputs exercise the complete UI lifecycle. The real
  // MediaPipe initialization test below separately checks the installed runtime.
  await page.route("**/node_modules/.vite/deps/@mediapipe_tasks-vision.js*", (route) => route.fulfill({
    contentType: "application/javascript",
    body: `
      export const FilesetResolver = { forVisionTasks: async () => ({}) };
      let frame = 0;
      export const FaceLandmarker = { createFromOptions: async () => ({ close() {}, detectForVideo() {
        frame++;
        const points = Array.from({length: 478}, () => ({x: .5, y: .5, z: 0}));
        points[33].x = .4; points[133].x = .6;
        points[362].x = .4; points[263].x = .6;
        points[159].y = points[386].y = .48;
        points[145].y = points[374].y = .52;
        points[468].y = points[473].y = window.__lookForward ? .5 : .518;
        return { faceLandmarks: frame === 10 ? [] : [points], facialTransformationMatrixes: [{data: [1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]}] };
      } }) };
      export const PoseLandmarker = { createFromOptions: async () => ({ close() {}, detectForVideo() {
        return { landmarks: [Array.from({length: 33}, (_, i) => ({ x: i % 2 ? .4 : .6, y: i < 23 ? .4 : .8, z: 0, visibility: window.__showHips || i < 23 ? 1 : 0 }))] };
      } }) };
    `,
  }));
  await page.goto("/capture");
  await page.getByRole("checkbox").check();
  await expect(page.getByText("Look at the camera lens, rather than down or to the side, to calibrate.", { exact: true })).toBeVisible();
  await expect(page.locator('input[type="file"]')).toHaveCount(0);
  // A held downward gaze must not become the baseline after three seconds.
  await page.waitForTimeout(3500);
  await expect(page.getByRole("progressbar", { name: "Gaze calibration progress" })).toHaveAttribute("value", "0");
  await page.evaluate(() => { (window as unknown as { __lookForward: boolean }).__lookForward = true; });
  await expect(page.getByText("Gaze calibrated · posture unavailable", { exact: true })).toBeVisible({ timeout: 20000 });
  await page.evaluate(() => { (window as unknown as { __showHips: boolean }).__showHips = true; });
  await expect(page.getByText("Calibrated · browser estimates active", { exact: true })).toBeVisible({ timeout: 15000 });
  await page.evaluate(() => { (window as unknown as { __lookForward: boolean }).__lookForward = false; });
  await expect(page.getByLabel("Current gaze direction")).toHaveText("Current gaze: Looking away or eyes unclear");
  await page.evaluate(() => { (window as unknown as { __lookForward: boolean }).__lookForward = true; });
  await page.getByRole("button", { name: "Recalibrate camera" }).click();
  await expect(page.getByRole("progressbar", { name: "Gaze calibration progress" })).toBeVisible();
  await expect(page.getByText("Calibrated · browser estimates active", { exact: true })).toBeVisible({ timeout: 15000 });
  await page.getByRole("checkbox").uncheck();
  await expect(page.getByLabel("Local camera preview")).toHaveCount(0);
});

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
