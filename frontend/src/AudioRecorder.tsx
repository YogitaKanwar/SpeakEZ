import { useEffect, useRef, useState } from "react";
import type { PracticeMode, ScoreResponse } from "./types";
import { authHeaders } from "./api";
import { cameraOff, type WebcamMetrics } from "./vision";
import { initialQuestion, type Question } from "./Interview";
import { rememberRecording } from "./replay";

const MAX_SECONDS = 180;
const MAX_BYTES = 10 * 1024 * 1024;
const newId = () => crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint8Array(16)),
  (value) => value.toString(16).padStart(2, "0")).join("");
type Phase = "idle" | "requesting" | "recording" | "ready" | "submitting" | "submitted";
type Props = {
  retryOf?: string;
  remainingSeconds?: number;
  question?: Question;
  onRecordingStart?: () => void;
  onRecordingStop?: () => WebcamMetrics;
  sessionId?: string;
  mode: PracticeMode;
  webcamEnabled: boolean;
  onResult: (result: ScoreResponse) => void;
  onBusyChange: (busy: boolean) => void;
  disabled: boolean;
};

export default function AudioRecorder({ mode, webcamEnabled, onResult, onBusyChange, disabled, sessionId, onRecordingStart, onRecordingStop, question = initialQuestion, retryOf, remainingSeconds }: Props) {
  const recordingLimit = Math.min(MAX_SECONDS, Math.max(1, remainingSeconds ?? MAX_SECONDS));
  const [phase, setPhase] = useState<Phase>("idle");
  const [simulated, setSimulated] = useState(true);
  const [seconds, setSeconds] = useState(0);
  const [level, setLevel] = useState(0);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const context = useRef<AudioContext | null>(null);
  const frame = useRef(0);
  const limitTimer = useRef(0);
  const started = useRef(0);
  const alive = useRef(true);
  const attempt = useRef(0);
  const abort = useRef<AbortController | null>(null);
  const session = useRef("");
  if (!session.current) session.current = newId();
  const metadata = useRef({});

  useEffect(() => {
    // Revoking consent applies even to an answer that was already recorded.
    if (!webcamEnabled) metadata.current = { ...metadata.current, webcam_enabled: false, webcam_metrics: cameraOff() };
  }, [webcamEnabled]);

  function release() {
    cancelAnimationFrame(frame.current);
    window.clearTimeout(limitTimer.current);
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
    void context.current?.close().catch(() => {});
    context.current = null;
  }

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      attempt.current += 1;
      if (recorder.current?.state === "recording") recorder.current.stop();
      release();
      abort.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!blob) { setUrl(""); return; }
    const objectUrl = URL.createObjectURL(blob);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [blob]);

  const busy = phase === "requesting" || phase === "recording" || phase === "submitting";
  useEffect(() => { onBusyChange(busy || phase === "ready"); }, [busy, phase, onBusyChange]);

  function stop() {
    if (recorder.current?.state === "recording") {
      setSeconds(Math.min(MAX_SECONDS, (performance.now() - started.current) / 1000));
      recorder.current.stop();
      release();
      setLevel(0);
    }
  }

  async function start() {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setError("Recording needs a supported browser on HTTPS or localhost.");
      return;
    }
    const currentAttempt = ++attempt.current;
    setBlob(null);
    setSeconds(0);
    setPhase("requesting");
    metadata.current = {
      session_id: sessionId ?? session.current, answer_id: newId(), mode,
      question_text: question.question_text, target_skill: question.target_skill, difficulty: question.difficulty,
      webcam_enabled: webcamEnabled,
      ...(retryOf ? { retry_of: retryOf } : {}),
    };
    try {
      const microphone = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      if (!alive.current || currentAttempt !== attempt.current) {
        microphone.getTracks().forEach((track) => track.stop());
        return;
      }
      stream.current = microphone;
      const mimeType = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"]
        .find((type) => MediaRecorder.isTypeSupported(type));
      const media = new MediaRecorder(microphone, mimeType ? { mimeType } : undefined);
      recorder.current = media;
      const chunks: Blob[] = [];
      let bytes = 0;
      let failed = false;
      media.ondataavailable = (event) => {
        if (event.data.size) { chunks.push(event.data); bytes += event.data.size; }
        if (bytes > MAX_BYTES && media.state === "recording") stop();
      };
      media.onerror = () => {
        failed = true;
        release();
        if (alive.current) {
          setError("The microphone recording failed. Please re-record.");
          setPhase("idle");
        }
      };
      media.onstop = () => {
        const webcam = webcamEnabled ? onRecordingStop?.() ?? cameraOff() : cameraOff();
        metadata.current = { ...metadata.current, webcam_enabled: webcam.enabled, webcam_metrics: webcam };
        release();
        if (!alive.current || failed) return;
        const duration = (performance.now() - started.current) / 1000;
        const recording = new Blob(chunks, { type: media.mimeType || chunks[0]?.type || "audio/webm" });
        setLevel(0);
        setSeconds(Math.min(MAX_SECONDS, duration));
        if (!recording.size || recording.size > MAX_BYTES || duration < 1) {
          setError("Record at least 1 second and keep the recording under 10 MiB.");
          setPhase("idle");
          return;
        }
        setBlob(recording);
        setPhase("ready");
      };
      // The meter is optional; recording still works if Web Audio is unavailable.
      let analyser: AnalyserNode | undefined;
      try {
        const audioContext = new AudioContext();
        context.current = audioContext;
        await audioContext.resume();
        analyser = audioContext.createAnalyser();
        analyser.fftSize = 256;
        audioContext.createMediaStreamSource(microphone).connect(analyser);
      } catch { /* Timer and recording remain available. */ }
      if (!alive.current || currentAttempt !== attempt.current) { release(); return; }
      started.current = performance.now();
      media.start(250);
      onRecordingStart?.();
      limitTimer.current = window.setTimeout(stop, recordingLimit * 1000);
      setPhase("recording");
      const samples = new Uint8Array(256);
      function tick() {
        if (media.state !== "recording") return;
        const elapsed = (performance.now() - started.current) / 1000;
        setSeconds(Math.min(MAX_SECONDS, elapsed));
        if (analyser) {
          analyser.getByteTimeDomainData(samples);
          const rms = Math.sqrt(samples.reduce((sum, value) => sum + ((value - 128) / 128) ** 2, 0) / samples.length);
          setLevel(Math.min(100, rms * 300));
        }
        if (elapsed >= recordingLimit) { stop(); return; }
        frame.current = requestAnimationFrame(tick);
      }
      tick();
    } catch (cause) {
      release();
      if (!alive.current) return;
      // Some browsers report a generic media error for an explicitly denied permission.
      const permission = await navigator.permissions?.query({ name: "microphone" as PermissionName }).catch(() => null);
      if (!alive.current) return;
      const denied = permission?.state === "denied" ||
        (cause instanceof DOMException && ["NotAllowedError", "SecurityError"].includes(cause.name));
      setError(denied ? "Microphone permission was denied. Allow it in your browser settings and try again."
        : "Could not start the microphone. Check that it is connected and available.");
      setPhase("idle");
    }
  }

  async function submit() {
    if (!blob || blob.size > MAX_BYTES || seconds < 1) return;
    setPhase("submitting");
    setError(null);
    const controller = new AbortController();
    abort.current = controller;
    const timeout = window.setTimeout(() => controller.abort(), 180000);
    const extension = blob.type.includes("mp4") ? "mp4" : blob.type.includes("ogg") ? "ogg" : "webm";
    const body = new FormData();
    body.append("audio", blob, `answer.${extension}`);
    body.append("metadata", JSON.stringify(metadata.current));
    try {
      const response = await fetch(sessionId ? "/answers" : "/api/audio/score", { method: "POST", body, signal: controller.signal, headers: sessionId ? authHeaders() : undefined });
      if (!response.ok) {
        const message = await response.json().catch(() => null);
        throw new Error(typeof message?.detail === "string" ? message.detail :
          typeof message?.detail?.message === "string" ? message.detail.message : `Upload failed (${response.status}).`);
      }
      const result = await response.json() as ScoreResponse;
      if (alive.current) { rememberRecording(result.answer_id, blob); setSimulated(result.simulated); onResult(result); setPhase("submitted"); }
    } catch (cause) {
      if (alive.current) {
        setError(cause instanceof DOMException && cause.name === "AbortError"
          ? "Upload timed out. You can retry this recording."
          : cause instanceof Error ? cause.message : "Upload failed. Please retry.");
        setPhase("ready");
      }
    } finally {
      window.clearTimeout(timeout);
      abort.current = null;
    }
  }

  return (
    <section className="mt-8 rounded-2xl border border-slate-200 bg-white p-5" aria-labelledby="record-heading">
      <h2 id="record-heading" className="text-lg font-bold">Record your answer</h2>
      <p className="mt-2 font-medium">{question.question_text}</p>
      <p className="mt-2 text-sm text-slate-600">1–180 seconds · up to 10 MiB. Audio is deleted after processing. Results identify simulated scores or model output; unavailable measurements stay empty.</p>
      <p className="mt-2 text-sm text-slate-600">Speech analysis supports English. Other languages may produce unreliable results.</p>
      <div className="mt-4 flex items-center gap-4">
        <span aria-label="Recording timer" className="font-mono">{Math.floor(seconds / 60).toString().padStart(2, "0")}:{Math.floor(seconds % 60).toString().padStart(2, "0")}</span>
        <meter aria-label="Microphone level" min={0} max={100} value={level} className="h-5 w-32" />
        <span role="status" className="text-sm text-slate-600">{phase === "requesting" ? "Waiting for microphone permission…" : phase === "recording" ? "Recording…" : phase === "submitting" ? "Uploading…" : phase === "submitted" ? (simulated ? "Uploaded · mock feedback below" : "Uploaded · model feedback below") : phase === "ready" ? "Ready for playback and upload" : "Ready to record"}</span>
      </div>
      <div className="mt-4 flex flex-wrap gap-3">
        {phase === "recording" ? (
          <button className="rounded-xl bg-red-700 px-4 py-2 font-semibold text-white" type="button" onClick={stop}>Stop recording</button>
        ) : (
          <button className="rounded-xl bg-accent px-4 py-2 font-semibold text-white disabled:opacity-50" type="button" disabled={busy || disabled} onClick={start}>{blob ? "Re-record" : "Start recording"}</button>
        )}
        {blob && <button className="rounded-xl border border-accent px-4 py-2 font-semibold text-accent disabled:opacity-50" type="button" disabled={busy || disabled || phase === "submitted"} onClick={submit}>Submit recording</button>}
      </div>
      {url && <audio aria-label="Recording playback" className="mt-4 w-full" controls src={url} preload="metadata" />}
      {blob && seconds < 5 && <p className="mt-3 text-sm text-amber-800">This answer is shorter than 5 seconds. A longer answer gives more useful evidence for feedback.</p>}
      {error && <p role="alert" className="mt-3 text-sm text-red-800">{error}</p>}
    </section>
  );
}
