import { mkdir, cp, access, writeFile } from "node:fs/promises";
import { resolve } from "node:path";

const root = resolve("public/vision");
await mkdir(root, { recursive: true });
await cp(resolve("node_modules/@mediapipe/tasks-vision/wasm"), resolve(root, "wasm"), { recursive: true });

for (const [name, url] of Object.entries({
  "face_landmarker.task": "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
  "pose_landmarker_lite.task": "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task",
})) {
  const destination = resolve(root, name);
  try { await access(destination); continue; } catch {}
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(300000) });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    await writeFile(destination, new Uint8Array(await response.arrayBuffer()));
    console.log(`Prepared local MediaPipe asset: ${name}`);
  } catch (err) {
    console.warn(`Warning: Could not pre-download ${name} (${err.message}), skipping.`);
  }
}
