// Capture real application interactions. No response interception or fabricated UI.
import { chromium, expect } from '../frontend/node_modules/@playwright/test/index.mjs';
import { spawn } from 'node:child_process';
import { createWriteStream, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const work = resolve(root, 'demo/.work');
mkdirSync(work, { recursive: true });
const scenes = JSON.parse(readFileSync(resolve(root, 'demo/scene_plan.json'), 'utf8'));
const narration = JSON.parse(readFileSync(resolve(work, 'narration_durations.json'), 'utf8'));
const microphone = resolve(root, 'test_fixtures/synthetic/audio/synthetic_01_clear.wav');
if (!existsSync(microphone)) throw new Error('Generate the existing synthetic audio fixtures first.');
const wait = (ms) => new Promise(resolve => setTimeout(resolve, ms));
const base = 'http://127.0.0.1:5173';
const children = [];
const evidence = { sourceCommit: '', viewport: { width: 1600, height: 900 }, microphone: 'test_fixtures/synthetic/audio/synthetic_01_clear.wav',
  provenance: 'actual browser capture; synthetic microphone; mock inference; no response interception', scenes: [], uploads: [], api: [], pageErrors: [], checks: {} };
let browser, context, page, video, started;
function launch(command, args, cwd, name, extra = {}) {
  const log = createWriteStream(resolve(work, `${name}.log`), { flags: 'w' });
  const child = spawn(command, args, { cwd, windowsHide: true, env: { ...process.env, ...extra }, stdio: ['ignore', 'pipe', 'pipe'] });
  child.stdout.pipe(log); child.stderr.pipe(log); children.push(child);
  return child;
}
async function up(url) {
  for (let i = 0; i < 120; i++) {
    try { const response = await fetch(url); if (response.ok) return await response.text(); } catch {}
    await wait(500);
  }
  throw new Error(`Server did not become ready: ${url}`);
}
async function focus(locator, center = true) {
  await locator.scrollIntoViewIfNeeded();
  await locator.evaluate((element, center) => element.scrollIntoView({ behavior: 'smooth', block: center ? 'center' : 'start' }), center);
  await wait(500);
}
async function click(locator) { await focus(locator); await locator.click(); await wait(550); }
async function nav(name) {
  await click(page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name, exact: true }));
}
async function uploaded() {
  const response = page.waitForResponse(r => r.url().endsWith('/answers') && r.request().method() === 'POST');
  await click(page.getByRole('button', { name: 'Submit recording', exact: true }));
  const result = await response;
  expect(result.status()).toBe(200);
  const body = await result.json();
  evidence.uploads.push({ status: result.status(), answer_id: body.answer_id, session_id: body.session_id,
    question_text: body.question_text, target_skill: body.target_skill, difficulty: body.difficulty,
    duration_sec: body.duration_sec, simulated: body.simulated, transcript: body.transcript,
    camera: body.webcam, flags: body.flags });
  return body;
}
async function record(seconds) {
  await click(page.getByRole('button', { name: 'Start recording', exact: true }));
  await expect(page.getByRole('status').filter({ hasText: /^Recording/ })).toBeVisible();
  await wait(seconds * 1000);
  await click(page.getByRole('button', { name: 'Stop recording', exact: true }));
  await expect(page.getByLabel('Recording playback')).toBeVisible();
}
async function scene(definition, action) {
  const begin = (Date.now() - started) / 1000;
  process.stdout.write(`SCENE ${definition.id} ${begin.toFixed(2)}s\n`);
  const row = { ...definition, start: begin };
  evidence.scenes.push(row);
  await action();
  const minimum = Math.max(definition.seconds, narration[definition.id] + 1.3);
  const remaining = minimum - (Date.now() - started) / 1000 + begin;
  if (remaining > 0) await wait(remaining * 1000);
  row.end = (Date.now() - started) / 1000;
  row.url = new URL(page.url()).pathname;
  await page.screenshot({ path: resolve(work, `scene_${definition.id}.png`) });
  writeFileSync(resolve(work, 'capture_evidence.json'), JSON.stringify(evidence, null, 2));
}

try {
  // Refuse to take over or terminate an unrelated running server.
  for (const url of ['http://127.0.0.1:8000/health', base]) {
    try { await fetch(url, { signal: AbortSignal.timeout(700) }); throw new Error(`Port occupied: ${url}`); }
    catch (error) { if (String(error).includes('Port occupied')) throw error; }
  }
  const revision = spawn('git', ['rev-parse', 'HEAD'], { cwd: root, windowsHide: true });
  let revisionText = ''; revision.stdout.on('data', data => revisionText += data);
  await new Promise(resolve => revision.on('close', resolve)); evidence.sourceCommit = revisionText.trim();
  const database = resolve(work, `demo-${Date.now()}.sqlite`).replaceAll('\\', '/');
  launch(resolve(root, 'backend/.venv/Scripts/python.exe'), ['-m', 'uvicorn', 'main:app', '--app-dir', 'backend', '--host', '127.0.0.1', '--port', '8000'], root, 'backend', {
    DATABASE_URL: `sqlite:///${database}`, ML_MODE: 'mock', APP_ENV: 'development', LLM_API_KEY: '', LLM_MODEL: '', LLM_ENDPOINT: '',
    ISOLATE_PROCESSING: 'false', RATE_LIMIT_PER_MINUTE: '10000', ADAPTIVE_PROCESSOR: 'ml.models.adaptive:next_drill',
  });
  launch(process.execPath, ['node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '5173', '--strictPort'], resolve(root, 'frontend'), 'frontend');
  evidence.health = JSON.parse(await up('http://127.0.0.1:8000/health')); await up(base);
  browser = await chromium.launch({ channel: 'chrome', headless: true, slowMo: 90, args: [
    '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', `--use-file-for-fake-audio-capture=${microphone}`, '--autoplay-policy=no-user-gesture-required',
  ] });
  context = await browser.newContext({ viewport: evidence.viewport, deviceScaleFactor: 1, reducedMotion: 'reduce',
    recordVideo: { dir: resolve(work, 'raw'), size: evidence.viewport } });
  page = await context.newPage(); video = page.video();
  page.on('pageerror', error => evidence.pageErrors.push(error.message));
  page.on('response', async response => {
    if (response.url().startsWith(base) && response.request().method() !== 'GET') {
      evidence.api.push({ time: started ? (Date.now() - started) / 1000 : 0, path: new URL(response.url()).pathname,
        method: response.request().method(), status: response.status() });
    }
  });
  started = Date.now();
  await page.goto(base); await expect(page.getByRole('heading', { name: 'Make your next answer your best one.' })).toBeVisible();
  let before, after;
  const actions = {
    home: async () => { await page.mouse.move(1100, 700); },
    modes: async () => {
      await click(page.getByRole('link', { name: 'Start Practice', exact: true }));
      await click(page.getByRole('button', { name: 'Focus 15 min' })); await wait(1700);
      await click(page.getByRole('button', { name: 'Full Mock 30 min' })); await wait(1700);
    },
    consent: async () => {
      await click(page.getByRole('button', { name: 'Daily Drill 5 min' }));
      const consent = page.getByRole('checkbox', { name: 'Enable camera for this session', exact: true });
      await focus(consent); await consent.check(); await wait(2100); await consent.uncheck();
      evidence.checks.camera_consent_toggled_and_off = !(await consent.isChecked());
    },
    drill: async () => {
      await nav('Home');
      await click(page.getByRole('button', { name: '5-minute Daily Drill', exact: true }));
      await expect(page.getByRole('heading', { name: 'Question 1 of 1', exact: true })).toBeVisible();
      await expect(page.getByRole('checkbox', { name: 'Camera for this session', exact: true })).not.toBeChecked();
      evidence.checks.daily_drill = true;
    },
    record: async () => { await record(12); },
    submit: async () => {
      before = await uploaded(); expect(before.simulated).toBe(true); expect(before.transcript).toBe('');
      expect(before.webcam.enabled).toBe(false); expect(before.scores.eye_contact).toBeNull();
      await focus(page.getByRole('heading', { name: 'Delivery scores', exact: true }));
    },
    replay: async () => {
      await click(page.getByRole('link', { name: 'Open Feedback', exact: true }));
      const audio = page.getByLabel('Feedback replay'); await focus(audio);
      const saved = await audio.evaluate(async element => Array.from(new Uint8Array(await (await fetch(element.currentSrc)).arrayBuffer())));
      writeFileSync(resolve(work, 'captured_microphone.webm'), Buffer.from(saved));
      const sceneStart = evidence.scenes.at(-1).start;
      const untilExcerpt = narration.replay + .9 - ((Date.now() - started) / 1000 - sceneStart);
      if (untilExcerpt > 0) await wait(untilExcerpt * 1000);
      evidence.replayAudioStart = (Date.now() - started) / 1000;
      await audio.evaluate(async element => { element.currentTime = 0; await element.play(); });
      await wait(3500);
      expect(await audio.evaluate(element => element.currentTime)).toBeGreaterThan(3);
      await audio.evaluate(element => { element.pause(); element.currentTime = 6; });
      evidence.checks.replay_played = true;
      evidence.checks.replay_seek_seconds = await audio.evaluate(element => element.currentTime);
      await expect(page.getByText('No timestamped events are available for this answer.', { exact: true })).toBeVisible();
    },
    retry: async () => {
      await click(page.getByRole('button', { name: 'Try Again · same question', exact: true }));
      await record(8);
      after = await uploaded();
      for (const key of ['question_text', 'target_skill', 'difficulty']) expect(after[key]).toBe(before[key]);
      expect(after.answer_id).not.toBe(before.answer_id);
    },
    comparison: async () => {
      // The application section uses aria-label, and its visible heading is the acceptance anchor.
      await expect(page.getByRole('heading', { name: 'Before / After', exact: true })).toBeVisible();
      await focus(page.getByRole('heading', { name: 'Before / After', exact: true }));
      await expect(page.getByText(/cannot establish an improvement in your voice/)).toBeVisible();
      const data = await page.evaluate(async ({ answer }) => {
        const token = localStorage.getItem('speakez-token'); const user = localStorage.getItem('speakez-user');
        return (await fetch(`/answers/${answer}/comparison`, { headers: { 'X-User-ID': user, 'X-User-Token': token } })).json();
      }, { session: after.session_id, answer: after.answer_id });
      expect(Object.values(data.comparison.deltas).every(value => value === 0)).toBe(true);
      evidence.checks.retry_comparison_zero_deltas = true;
    },
    sample: async () => {
      await focus(page.getByRole('button', { name: 'Try a sample answer', exact: true }));
      const response = page.waitForResponse('**/api/score');
      await click(page.getByRole('button', { name: 'Try a sample answer', exact: true }));
      const body = await (await response).json(); expect(body.simulated).toBe(true); expect(body.words.length).toBeGreaterThan(0);
      await focus(page.getByRole('heading', { name: 'Replay and evidence', exact: true })); await wait(2000);
      await focus(page.getByRole('heading', { name: 'Transcript', exact: true })); await wait(3000);
      expect(await page.locator('mark').count()).toBeGreaterThan(0);
      evidence.checks.builtin_sample_transcript = true;
      evidence.checks.sample_timeline_disabled_without_audio = await page.getByRole('button', { name: 'Filler at 10.68 seconds', exact: true }).isDisabled();
    },
    focus: async () => {
      await nav('Mode Select'); await click(page.getByRole('button', { name: 'Focus 15 min' }));
      await click(page.getByRole('button', { name: 'Start selected session', exact: true }));
      await expect(page.getByRole('heading', { name: 'Question 1 of 3', exact: true })).toBeVisible();
      await wait(1500); await click(page.getByRole('button', { name: 'Next question', exact: true }));
      await wait(1500); await click(page.getByRole('button', { name: 'Next question', exact: true }));
      await expect(page.getByRole('heading', { name: 'Question 3 of 3', exact: true })).toBeVisible(); evidence.checks.focus_three_questions = true;
    },
    full: async () => {
      await nav('Mode Select'); await click(page.getByRole('button', { name: 'Full Mock 30 min' }));
      await click(page.getByRole('button', { name: 'Start selected session', exact: true }));
      await expect(page.getByRole('heading', { name: 'Question 1 of 6', exact: true })).toBeVisible();
      await wait(1700); await click(page.getByRole('button', { name: 'Ask follow-up', exact: true }));
      await expect(page.getByRole('heading', { name: 'Question 2 of 7', exact: true })).toBeVisible(); evidence.checks.full_six_plus_followup = true;
    },
    dashboard: async () => {
      await nav('Dashboard'); await expect(page.getByText('2 feedback results', { exact: true })).toBeVisible(); await wait(1500);
      await click(page.getByRole('button', { name: 'Load 12-session demo', exact: true }));
      await expect(page.getByText('12 feedback results', { exact: true })).toBeVisible();
      await focus(page.getByRole('img', { name: 'Persisted score trends' })); await wait(2000);
      await page.getByLabel('Camera filter').selectOption('off');
      await expect(page.getByText('6 feedback results', { exact: true })).toBeVisible();
      await focus(page.getByRole('img', { name: 'Persisted score trends' })); evidence.checks.dashboard_and_filter = true;
    },
    privacy: async () => { await nav('Privacy'); await focus(page.getByRole('heading', { name: 'Privacy', exact: true })); },
    architecture: async () => { await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'smooth' })); },
    close: async () => { await nav('Home'); await page.mouse.move(1250, 760); },
  };
  for (const definition of scenes) await scene(definition, actions[definition.id]);
  evidence.checks.no_page_errors = evidence.pageErrors.length === 0;
  expect(evidence.pageErrors).toEqual([]);
  expect(evidence.api.filter(row => row.status >= 400)).toEqual([]);
  evidence.elapsedSeconds = (Date.now() - started) / 1000;
  await context.close(); context = null;
  evidence.rawVideo = await video.path();
  evidence.completed = true;
  writeFileSync(resolve(work, 'capture_evidence.json'), JSON.stringify(evidence, null, 2));
  process.stdout.write(`CAPTURE COMPLETE ${evidence.elapsedSeconds.toFixed(2)}s ${evidence.rawVideo}\n`);
} catch (error) {
  evidence.completed = false; evidence.failure = String(error);
  if (page) await page.screenshot({ path: resolve(work, 'failure.png'), fullPage: true }).catch(() => {});
  writeFileSync(resolve(work, 'capture_evidence.json'), JSON.stringify(evidence, null, 2));
  process.stderr.write(String(error.stack ?? error) + '\n'); process.exitCode = 1;
} finally {
  if (context) await context.close().catch(() => {});
  if (browser) await browser.close().catch(() => {});
  for (const child of children.reverse()) child.kill();
}
