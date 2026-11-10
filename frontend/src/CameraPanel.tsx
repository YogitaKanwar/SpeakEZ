import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import type { FaceLandmarker, PoseLandmarker } from "@mediapipe/tasks-vision";
import { aggregate, cameraOff, captureCsv, defaults, extractFeatures, mean, parseClassifier, type Classifier, type Features, type Row, type WebcamMetrics } from "./vision";

export type CameraHandle = { begin: () => void; end: () => WebcamMetrics; csv: (label: string) => string; ready: () => boolean };
type Props = { enabled: boolean; onDisable: () => void };
export default forwardRef<CameraHandle, Props>(function CameraPanel({ enabled, onDisable }, ref) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const rows = useRef<Row[]>([]);
  const neutral = useRef<Features | null>(null);
  const recording = useRef<number | null>(null);
  const classifier = useRef<Classifier>(defaults);
  const [status, setStatus] = useState("Camera off");
  const [ready, setReady] = useState(false);
  const [note, setNote] = useState("");
  const [classifierLabel, setClassifierLabel] = useState("Rule-based fallback");

  useImperativeHandle(ref, () => ({
    begin() { rows.current = []; recording.current = performance.now(); },
    end() { const duration = recording.current === null ? 0 : (performance.now() - recording.current) / 1000; recording.current = null; return enabled ? aggregate(rows.current, neutral.current, duration, classifier.current) : cameraOff(); },
    csv(label) { return captureCsv(rows.current, label); },
    ready() { return ready; },
  }), [enabled, ready]);

  useEffect(() => {
    let alive = true;
    let face: FaceLandmarker | null = null;
    let pose: PoseLandmarker | null = null;
    let timeout = 0;
    let calibrating: Features[] = [];
    let calibrationStarted: number | null = null;
    setReady(false); neutral.current = null; rows.current = []; recording.current = null;
    if (!enabled) { setStatus("Camera off"); return; }
    setNote("");
    async function initialize() {
      try {
        setStatus("Requesting camera permission…");
        const media = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 }, audio: false });
        if (!alive) { media.getTracks().forEach((track) => track.stop()); return; }
        stream.current = media;
        if (video.current) { video.current.srcObject = media; await video.current.play(); }
        setStatus("Loading local face and posture models…");
        const { FilesetResolver, FaceLandmarker, PoseLandmarker } = await import("@mediapipe/tasks-vision");
        const files = await FilesetResolver.forVisionTasks("/vision/wasm");
        face = await FaceLandmarker.createFromOptions(files, { baseOptions: { modelAssetPath: "/vision/face_landmarker.task", delegate: "CPU" }, runningMode: "VIDEO", numFaces: 1, outputFacialTransformationMatrixes: true });
        pose = await PoseLandmarker.createFromOptions(files, { baseOptions: { modelAssetPath: "/vision/pose_landmarker_lite.task", delegate: "CPU" }, runningMode: "VIDEO", numPoses: 1 });
        if (!alive) { face.close(); pose.close(); return; }
        setStatus("Look at the camera and sit upright for 3 seconds to calibrate.");
        async function tick() {
          if (!alive || !video.current || !face || !pose) return;
          try {
            if (video.current.readyState >= 2) {
              const timestamp = performance.now();
              const features = extractFeatures(face.detectForVideo(video.current, timestamp), pose.detectForVideo(video.current, timestamp));
              if (!neutral.current) {
                if (features.face_visible && features.pose_visible) {
                  calibrationStarted ??= timestamp;
                  calibrating.push(features);
                  if (timestamp - calibrationStarted >= 3000 && calibrating.length >= 15) { neutral.current = mean(calibrating); setReady(true); setStatus("Calibrated · browser estimates active"); }
                } else { calibrating = []; calibrationStarted = null; }
              }
              if (recording.current !== null && neutral.current) rows.current.push({ ...features, time_sec: (timestamp - recording.current) / 1000 });
            }
          } catch { setNote("Camera processing failed. Continuing with audio only."); onDisable(); return; }
          timeout = window.setTimeout(tick, 100);
        }
        void tick();
      } catch {
        if (alive) { setNote("Camera unavailable or permission denied. Audio practice still works."); onDisable(); }
      }
    }
    void initialize();
    return () => { alive = false; window.clearTimeout(timeout); stream.current?.getTracks().forEach((track) => track.stop()); stream.current = null; face?.close(); pose?.close(); if (video.current) video.current.srcObject = null; };
  }, [enabled]);

  async function loadClassifier(file: File | undefined) {
    if (!file) return;
    try {
      if (file.size > 65536) throw new Error("Classifier exceeds 64 KiB.");
      classifier.current = parseClassifier(JSON.parse(await file.text())); setClassifierLabel("Member A JSON classifier");
    } catch (error) { setStatus(error instanceof Error ? error.message : "Invalid classifier."); }
  }
  return <section className="mt-5 rounded-2xl border border-slate-200 bg-white p-4" aria-label="Browser camera processing">
    <h2 className="font-bold">Optional camera · local processing</h2>
    <p className="mt-2 text-sm" aria-live="polite">{status}</p>
    {note && <p className="mt-2 text-sm text-amber-800">{note}</p>}
    {enabled && <><video ref={video} muted autoPlay playsInline className="mt-3 max-h-48 w-full rounded-xl object-contain" aria-label="Local camera preview" />
      <p className="mt-2 text-xs text-slate-600">{classifierLabel}. These gaze/posture estimates are coaching proxies, not validated attention or personality measurements. If calibration is incomplete, the upload uses audio only.</p>
      <label className="mt-3 block text-sm">Load webcam classifier JSON<input className="mt-2 block max-w-full" type="file" accept="application/json,.json" onChange={(event) => void loadClassifier(event.target.files?.[0])} /></label></>}
  </section>;
});
