import { expect, test } from "@playwright/test";

// Use installed Chrome for native denial; bundled headless Chromium reports a
// generic NotSupportedError in this environment even for an explicitly denied mic.
test.use({ channel: "chrome", launchOptions: { args: ["--use-fake-device-for-media-stream"] } });

test("microphone denied gives an actionable error", async ({ page, context }) => {
  const cdp = await context.newCDPSession(page);
  await cdp.send("Browser.setPermission", {
    permission: { name: "microphone" }, setting: "denied", origin: "http://127.0.0.1:5173",
  });
  await page.goto("/session");
  await page.getByRole("button", { name: "Start recording", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Microphone permission was denied");
  await expect(page.getByRole("button", { name: "Start recording", exact: true })).toBeEnabled();
});

test("camera denial falls back to camera off without blocking audio practice", async ({ page, context }) => {
  const cdp = await context.newCDPSession(page);
  await cdp.send("Browser.setPermission", { permission: { name: "camera" }, setting: "denied", origin: "http://127.0.0.1:5173" });
  await page.goto("/modes");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Start selected session" }).click();
  await expect(page.getByText("Camera unavailable or permission denied. Audio practice still works.")).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "Camera for this session", exact: true })).not.toBeChecked();
  await expect(page.getByRole("button", { name: "Start recording", exact: true })).toBeEnabled();
});
