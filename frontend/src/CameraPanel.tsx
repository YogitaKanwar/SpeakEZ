import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import type { FaceLandmarker, PoseLandmarker } from "@mediapipe/tasks-vision";
import { aggregate, cameraOff, captureCsv, defaults, extractFeatures, gazeCalibrationIssue, type Features, type Row, type WebcamMetrics } from "./vision";
import { Calibration } from "./calibration";

export type CameraHandle = { begin: () => void; end: () => WebcamMetrics; csv: (label: string) => string; ready: () => boolean };
type Props = { enabled: boolean; onDisable: () => void };
export default forwardRef<CameraHandle, Props>(function CameraPanel({ enabled, onDisable }, ref) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const rows = useRef<Row[]>([]);
  const neutral = useRef<Features | null>(null);
  const recording = useRef<number | null>(null);
  const [status, setStatus] = useState("Camera off");
  const [ready, setReady] = useState(false);
  const [note, setNote] = useState("");
  const [progress, setProgress] = useState(0);
  const [revision, setRevision] = useState(0);
  const [gazeDirection, setGazeDirection] = useState("No face detected");

  useImperativeHandle(ref, () => ({
    begin() { rows.current = []; recording.current = performance.now(); },
    end() { const duration = recording.current === null ? 0 : (performance.now() - recording.current) / 1000; recording.current = null; return enabled ? aggregate(rows.current, neutral.current, duration, defaults) : cameraOff(); },
    csv(label) { return captureCsv(rows.current, label); },
    ready() { return ready; },
  }), [enabled, ready]);

  useEffect(() => {
    let alive = true;
    let face: FaceLandmarker | null = null;
    let pose: PoseLandmarker | null = null;
    let timeout = 0;
    const gazeCalibration = new Calibration();
    const postureCalibration = new Calibration();
    let media: MediaStream | null = null;
    let lastVideoTime = -1;
    setProgress(0);
    setReady(false); neutral.current = null; rows.current = []; recording.current = null;
    if (!enabled) { setStatus("Camera off"); return; }
    setNote("");
    async function initialize() {
      try {
        setStatus("Requesting camera permission…");
        media = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 640 }, height: { ideal: 480 } }, audio: false });
        if (!alive) { media.getTracks().forEach((track) => track.stop()); return; }
        stream.current = media;
        if (video.current) { video.current.srcObject = media; await video.current.play(); }
        setStatus("Loading local face and posture models…");
        const { FilesetResolver, FaceLandmarker, PoseLandmarker } = await import("@mediapipe/tasks-vision");
        if (!alive) return;
        const files = await FilesetResolver.forVisionTasks("/vision/wasm");
        if (!alive) return;
        face = await FaceLandmarker.createFromOptions(files, { baseOptions: { modelAssetPath: "/vision/face_landmarker.task", delegate: "CPU" }, runningMode: "VIDEO", numFaces: 1, outputFacialTransformationMatrixes: true });
        if (!alive) { face.close(); return; }
        pose = await PoseLandmarker.createFromOptions(files, { baseOptions: { modelAssetPath: "/vision/pose_landmarker_lite.task", delegate: "CPU" }, runningMode: "VIDEO", numPoses: 1 });
        if (!alive) { face.close(); pose.close(); return; }
        setStatus("Look at the camera and sit upright for 3 seconds to calibrate.");
        async function tick() {
          if (!alive || !video.current || !face || !pose) return;
          try {
            if (video.current.readyState >= 2 && video.current.currentTime !== lastVideoTime) {
              lastVideoTime = video.current.currentTime;
              const timestamp = performance.now();
              const faceResult = face.detectForVideo(video.current, timestamp);
              const features = extractFeatures(faceResult, pose.detectForVideo(video.current, timestamp));
              const gazeIssue = gazeCalibrationIssue(faceResult, features);
              setGazeDirection(!features.face_visible ? "No face detected" : gazeIssue ? "Looking away or eyes unclear" : "Approximately toward camera");
              // Freeze the baseline during an answer so its scores use one reference.
              if (recording.current === null || !neutral.current) {
                const gaze = gazeCalibration.update(features, timestamp, "face_visible", gazeIssue === null);
                const posture = postureCalibration.update(features, timestamp, "pose_visible");
                setProgress(gazeCalibration.progress());
                if (gaze) {
                  neutral.current = { ...gaze, pose_visible: posture ? 1 : 0,
                    shoulder_tilt: posture?.shoulder_tilt ?? 0, torso_lean: posture?.torso_lean ?? 0 };
                  setReady(true);
                  setStatus(posture ? "Calibrated · browser estimates active" : "Gaze calibrated · posture unavailable");
                }
                setNote(!gaze && gazeIssue ? gazeIssue
                  : !posture ? "For posture calibration, move back or tilt the camera to include both shoulders and hips. Gaze can calibrate separately." : "");
              }
              if (recording.current !== null && neutral.current) rows.current.push({ ...features, gaze_forward: gazeIssue === null, time_sec: (timestamp - recording.current) / 1000 });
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
    return () => { alive = false; window.clearTimeout(timeout); media?.getTracks().forEach((track) => track.stop()); if (stream.current === media) { stream.current = null; if (video.current) video.current.srcObject = null; } face?.close(); pose?.close(); };
  }, [enabled, revision]);

  return <section className="mt-5 rounded-2xl border border-slate-200 bg-white p-4" aria-label="Browser camera processing">
    <h2 className="font-bold">Optional camera · local processing</h2>
    <p className="mt-2 text-sm" aria-live="polite">{status}</p>
    {note && <p className="mt-2 text-sm text-amber-800">{note}</p>}
    {enabled && <><video ref={video} muted autoPlay playsInline className="mt-3 max-h-48 w-full rounded-xl object-contain" aria-label="Local camera preview" />
      {!ready && <div className="mt-2 text-sm"><label>Gaze calibration: {progress}%<progress className="ml-2" aria-label="Gaze calibration progress" value={progress} max={100} /></label></div>}
      {ready && <p className="mt-2 text-sm" aria-label="Current gaze direction">Current gaze: {gazeDirection}</p>}
      <button type="button" className="mt-3 rounded-xl border p-2 text-sm" onClick={() => { if (recording.current !== null) { setNote("Finish recording before recalibrating."); return; } setRevision((value) => value + 1); }}>Recalibrate camera</button>
      <p className="mt-2 text-xs text-slate-600">Look directly at the camera lens while calibration fills. The framing check can reject obvious downward or sideways looks but cannot verify exact eye contact. After calibration, looking away affects your recording estimates; it does not erase the baseline. If gaze calibration is incomplete, the upload uses audio only.</p></>}
  </section>;
});
