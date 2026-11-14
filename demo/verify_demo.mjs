// Verify the final MP4 through a real browser decoder and native playback.
import { chromium, expect } from '../frontend/node_modules/@playwright/test/index.mjs';
import { createServer } from 'node:http';
import { createReadStream, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const file = resolve(root, 'demo/SpeakEZ_Final_Demo.mp4');
const work = resolve(root, 'demo/.work');
const evidence = JSON.parse(readFileSync(resolve(work, 'capture_evidence.json'), 'utf8'));
const size = statSync(file).size;
const server = createServer((request, response) => {
  if (request.url !== '/video.mp4') {
    response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    return response.end('<!doctype html><title>SpeakEZ final MP4 playback verification</title><body style="margin:0;background:#0b1824"><video style="width:100%;height:100vh" controls autoplay src="/video.mp4"></video>');
  }
  const range = request.headers.range;
  if (range) {
    const [startString, endString] = range.replace('bytes=', '').split('-');
    const start = Number(startString); const end = Math.min(Number(endString || size - 1), size - 1);
    response.writeHead(206, { 'Content-Type': 'video/mp4', 'Content-Length': end - start + 1,
      'Accept-Ranges': 'bytes', 'Content-Range': `bytes ${start}-${end}/${size}` });
    createReadStream(file, { start, end }).pipe(response);
  } else {
    response.writeHead(200, { 'Content-Type': 'video/mp4', 'Content-Length': size, 'Accept-Ranges': 'bytes' });
    createReadStream(file).pipe(response);
  }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
let browser;
try {
  browser = await chromium.launch({ channel: 'chrome', headless: true, args: ['--autoplay-policy=no-user-gesture-required'] });
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  await page.goto(`http://127.0.0.1:${server.address().port}`);
  const video = page.locator('video');
  await expect.poll(() => video.evaluate(element => element.readyState)).toBeGreaterThanOrEqual(2);
  const initial = await video.evaluate(element => ({ width: element.videoWidth, height: element.videoHeight, duration: element.duration,
    mp4Support: element.canPlayType('video/mp4'), error: element.error?.message ?? null }));
  expect(initial.width).toBe(1920); expect(initial.height).toBe(1080);
  expect(initial.duration).toBeGreaterThanOrEqual(180); expect(initial.duration).toBeLessThanOrEqual(240); expect(initial.error).toBeNull();
  await video.evaluate(async element => { element.currentTime = 0; await element.play(); });
  await expect.poll(() => video.evaluate(element => element.currentTime)).toBeGreaterThan(1);
  const positions = [];
  for (const id of ['record', 'comparison', 'sample', 'dashboard', 'architecture']) {
    const scene = evidence.scenes.find(scene => scene.id === id);
    const target = scene.start + Math.min(7, (scene.end - scene.start) / 2);
    await video.evaluate(async (element, time) => {
      await new Promise(resolve => { element.addEventListener('seeked', resolve, { once: true }); element.currentTime = time; });
      await element.play();
    }, target);
    await expect.poll(() => video.evaluate(element => element.currentTime)).toBeGreaterThan(target + .2);
    await video.evaluate(element => element.pause());
    await page.screenshot({ path: resolve(work, `verified_${id}.png`) });
    positions.push({ scene: id, target, observed: await video.evaluate(element => element.currentTime) });
  }
  const quality = await video.evaluate(element => ({ decodedFrames: element.getVideoPlaybackQuality().totalVideoFrames,
    droppedFrames: element.getVideoPlaybackQuality().droppedVideoFrames, error: element.error?.message ?? null,
    audioDecodedBytes: element.webkitAudioDecodedByteCount ?? null }));
  expect(quality.decodedFrames).toBeGreaterThan(0); expect(quality.error).toBeNull();
  const result = { passed: true, ...initial, positions, quality, browser: 'installed Google Chrome; real HTMLVideoElement decoder' };
  writeFileSync(resolve(work, 'playback_verification.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
} finally {
  if (browser) await browser.close();
  server.closeAllConnections();
  await new Promise(resolve => server.close(resolve));
}
