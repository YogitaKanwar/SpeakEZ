import { expect, test } from "@playwright/test";

test("B2 all seven pages, browser history, mock feedback, dashboard and resume preview", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Start Practice", exact: true }).click();
  await expect(page).toHaveURL(/\/modes$/);
  await page.getByRole("button", { name: "Full Mock 30 min" }).click();
  await page.getByRole("button", { name: "Start selected session" }).click();
  await expect(page.getByRole("heading", { name: "Session practice" })).toBeVisible();
  const response = page.waitForResponse("**/api/score");
  await page.getByRole("button", { name: "Try a sample answer" }).click();
  expect((await (await response).json()).mode).toBe("full_30");
  await page.getByRole("link", { name: "Open Feedback" }).click();
  await expect(page.getByRole("heading", { name: "Feedback", exact: true })).toBeVisible();
  await expect(page.getByText("Eye contact: Camera off", { exact: true })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "Main navigation" });
  await nav.getByRole("link", { name: "Dashboard", exact: true }).click();
  await page.getByLabel("Data view", { exact: true }).selectOption("samples");
  await expect(page.getByText("1 feedback result", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Open feedback / }).click();
  await expect(page).toHaveURL(/\/feedback\?/);
  await page.goBack();
  await expect(page).toHaveURL(/\/dashboard$/);
  await nav.getByRole("link", { name: "Resume", exact: true }).click();
  await page.getByLabel("Resume text").fill("Demo resume draft");
  await page.getByLabel("Job description", { exact: true }).fill("Demo job");
  await page.getByRole("button", { name: "Preview standard practice session" }).click();
  await expect(page).toHaveURL(/\/session$/);
  await nav.getByRole("link", { name: "Privacy", exact: true }).click();
  await expect(page.getByText(/Video never leaves the browser/)).toBeVisible();
  await page.getByRole("button", { name: "Clear this tab's practice data" }).click();
  await nav.getByRole("link", { name: "Dashboard", exact: true }).click();
  await page.getByLabel("Data view", { exact: true }).selectOption("samples");
  await expect(page.getByText("1 feedback result", { exact: true })).toBeVisible();
  await nav.getByRole("link", { name: "Home", exact: true }).click();
  await page.getByRole("button", { name: "5-minute Daily Drill", exact: true }).click();
  await expect(page.getByText(/Current mode: Daily Drill/)).toBeVisible();
});

test("camera consent resets on new session and reload and never persists to storage", async ({ page }) => {
  await page.goto("/modes");
  const consent = page.getByRole("checkbox", { name: "Enable camera for this session" });
  await expect(consent).not.toBeChecked();
  await expect(page.getByText(/Only summary numbers may be sent/)).toBeVisible();
  await consent.check();
  await page.getByRole("button", { name: "Start selected session" }).click();
  const camera = page.getByRole("checkbox", { name: "Camera for this session", exact: true });
  await expect(camera).toBeChecked();
  await camera.uncheck();
  const response = page.waitForResponse("**/api/score");
  await page.getByRole("button", { name: "Try a sample answer" }).click();
  expect((await (await response).json()).webcam.enabled).toBe(false);
  expect(await page.evaluate(() => ({ local: Object.keys(localStorage).sort(), session: Object.keys(sessionStorage) })))
    .toEqual({ local: ["speakez-feedback", "speakez-theme", "speakez-token", "speakez-user"], session: [] });
  await camera.check();
  await page.reload();
  await expect(camera).not.toBeChecked();
  await camera.check();
  await page.getByRole("button", { name: "End session" }).click();
  await expect(consent).not.toBeChecked();
  await consent.check();
  await page.getByRole("button", { name: "Start selected session" }).click();
  await page.getByRole("navigation").getByRole("link", { name: "Home", exact: true }).click();
  await page.getByRole("button", { name: "5-minute Daily Drill", exact: true }).click();
  await expect(camera).not.toBeChecked();
});

test("revoking camera during recording changes upload consent and requests audio only", async ({ page }) => {
  await page.addInitScript(() => {
    const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    (window as unknown as { captureRequests: MediaStreamConstraints[] }).captureRequests = [];
    navigator.mediaDevices.getUserMedia = (constraints) => {
      (window as unknown as { captureRequests: MediaStreamConstraints[] }).captureRequests.push(constraints ?? {});
      return original(constraints);
    };
  });
  await page.goto("/modes");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Start selected session" }).click();
  await page.getByRole("button", { name: "Start recording", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Recording…");
  await expect.poll(async () => { const [minutes, seconds] = (await page.getByLabel("Recording timer").innerText()).split(":").map(Number); return minutes * 60 + seconds; }, { timeout: 10000 }).toBeGreaterThanOrEqual(2);
  await page.getByRole("checkbox").uncheck();
  await page.getByRole("button", { name: "Stop recording" }).click();
  const response = page.waitForResponse("**/answers");
  await page.getByRole("button", { name: "Submit recording", exact: true }).click();
  const result = await (await response).json();
  expect(result.webcam.enabled).toBe(false);
  expect(result.scores.eye_contact).toBeNull();
  const requests = await page.evaluate(() => (window as unknown as { captureRequests: MediaStreamConstraints[] }).captureRequests);
  expect(requests).toContainEqual({ audio: true, video: false });
  const cameraRequests = requests.filter((request) => request.video);
  expect(cameraRequests.length).toBeGreaterThanOrEqual(1);
  expect(cameraRequests.length).toBeLessThanOrEqual(2); // React StrictMode runs effect setup twice in development.
  expect(cameraRequests.every((request) => request.audio === false)).toBe(true);
});

for (const width of [375, 768, 1440]) {
  test(`responsive navigation and light/dark mode at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await page.getByRole("button", { name: "Dark mode", exact: true }).click();
    await expect(page.locator("html")).toHaveClass("dark");
    for (const path of ["/", "/modes", "/session", "/feedback", "/resume", "/dashboard", "/privacy"]) {
      await page.goto(path);
      await expect(page.locator("h1")).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    }
    await expect(page.getByRole("button", { name: "Light mode", exact: true })).toBeVisible();
    await page.screenshot({ path: test.info().outputPath(`b2-dark-${width}.png`), fullPage: true });
    await page.getByRole("button", { name: "Light mode", exact: true }).click();
    await expect(page.locator("html")).not.toHaveClass("dark");
    await page.goto("/modes");
    await page.screenshot({ path: test.info().outputPath(`b2-light-${width}.png`), fullPage: true });
  });
}

test("unknown route returns usable navigation", async ({ page }) => {
  await page.goto("/unknown");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
  await page.getByRole("link", { name: "Return Home", exact: true }).click();
  await expect(page).toHaveURL("http://127.0.0.1:5173/");
});
