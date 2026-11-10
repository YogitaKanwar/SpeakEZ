import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { PracticeMode } from "./types";
import type { ScoreResponse } from "./types";
import AudioRecorder from "./AudioRecorder";
import { authHeaders } from "./api";
import CameraPanel, { type CameraHandle } from "./CameraPanel";
import type { Question } from "./Interview";

const ScoreChart = lazy(() => import("./ScoreChart"));

export const modes: { id: PracticeMode; name: string; detail: string }[] = [
  { id: "drill_5", name: "Daily Drill", detail: "5 min · one question" },
  { id: "focus_15", name: "Focus", detail: "15 min · three questions" },
  { id: "full_30", name: "Full Mock", detail: "30 min · six questions" },
];

const scoreNames: Record<string, string> = {
  fluency: "Fluency",
  prosody: "Prosody",
  disfluency: "Disfluency",
  relevance: "Relevance",
  structure: "Structure",
  delivery_overall: "Overall delivery",
};

type Props = {
  question?: Question;
  sessionId?: string;
  view: "session" | "feedback";
  mode: PracticeMode;
  setMode: (mode: PracticeMode) => void;
  webcamEnabled: boolean;
  setWebcamEnabled: (enabled: boolean) => void;
  result: ScoreResponse | null;
  setResult: (result: ScoreResponse) => void;
  fromRecording: boolean;
  setFromRecording: (value: boolean) => void;
};

export default function Practice({ view, mode, setMode, webcamEnabled, setWebcamEnabled,
  result, setResult, fromRecording, setFromRecording, sessionId, question }: Props) {
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [recorderBusy, setRecorderBusy] = useState(false);
  const mounted = useRef(true);
  const sampleController = useRef<AbortController | null>(null);
  const camera = useRef<CameraHandle>(null);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; sampleController.current?.abort(); };
  }, []);

  async function runSample() {
    setLoading(true);
    setError(null);
    const controller = new AbortController();
    sampleController.current = controller;
    try {
      const response = await fetch("/api/score", {
        method: "POST",
        signal: controller.signal,
        headers: { "Content-Type": "application/json", ...(sessionId ? authHeaders() : {}) },
        body: JSON.stringify({
          mode,
          ...(question ? { question_text: question.question_text, target_skill: question.target_skill, difficulty: question.difficulty } : {}),
          ...(sessionId ? { session_id: sessionId, answer_id: crypto.randomUUID() } : {}),
          webcam_enabled: webcamEnabled,
        }),
      });
      if (!response.ok) {
        throw new Error(`Scoring request failed (${response.status}): ${await response.text()}`);
      }
      const data = (await response.json()) as ScoreResponse;
      if (!mounted.current) return;
      setResult(data);
      setFromRecording(false);
    } catch (requestError) {
      if (!mounted.current) return;
      setError(
        requestError instanceof Error
          ? requestError.message
          : "The scoring request failed for an unknown reason.",
      );
    } finally {
      if (mounted.current) setLoading(false);
    }
  }

  const chartData = result
    ? Object.entries(result.scores)
        .filter((entry): entry is [string, number] => entry[0] in scoreNames && entry[1] !== null)
        .map(([key, value]) => ({ name: scoreNames[key], score: value }))
    : [];

  return (
    <div className="bg-canvas text-ink">


      <div className="mx-auto max-w-6xl">
        {view === "session" && (<section className="grid gap-10 lg:grid-cols-[1.05fr_0.95fr] lg:items-center">
          <div>
            <p className="mb-4 text-sm font-bold uppercase tracking-[0.18em] text-accent">
              Practice with purpose
            </p>
            <h1 className="max-w-xl text-4xl font-bold leading-tight tracking-tight sm:text-5xl">
              Session practice
            </h1>
            <p className="mt-5 max-w-xl text-lg leading-8 text-slate-600">
              Get a clear view of your delivery, evidence from your answer, and a
              practical next step.
            </p>

            <div className="mt-8 grid gap-3 sm:grid-cols-3">
              {modes.map((item) => (
                <button
                  aria-pressed={mode === item.id}
                  disabled={recorderBusy || loading}
                  className={`rounded-2xl border p-4 text-left transition ${
                    mode === item.id
                      ? "border-accent bg-white shadow-card ring-1 ring-accent"
                      : "border-slate-200 bg-white/70 hover:border-slate-300"
                  }`}
                  key={item.id}
                  onClick={() => setMode(item.id)}
                  type="button"
                >
                  <span className="block font-semibold">{item.name}</span>
                  <span className="mt-1 block text-xs text-slate-500">{item.detail}</span>
                </button>
              ))}
            </div>

            <div className="mt-5 flex flex-wrap items-center gap-4">
              <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-700">
                <input
                  checked={webcamEnabled}
                  disabled={loading || (recorderBusy && !webcamEnabled)}
                  className="h-4 w-4 accent-accent"
                  onChange={(event) => setWebcamEnabled(event.target.checked)}
                  type="checkbox"
                />
                Camera for this session
              </label>
              <button
                className="rounded-xl bg-accent px-5 py-3 font-semibold text-white shadow-card transition hover:bg-teal-800 disabled:cursor-wait disabled:opacity-60"
                disabled={loading || recorderBusy || !sessionId}
                onClick={runSample}
                type="button"
              >
                {loading ? "Scoring sample…" : "Try a sample answer"}
              </button>
            </div>
            {error && (
              <p className="mt-4 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800" role="alert">
                {error}
              </p>
            )}
            <p className="mt-3 text-sm leading-6 text-slate-600">Camera consent applies only to this session. Video stays in the browser and is never uploaded; only summary numbers may be sent. You can turn it off at any time.</p>
            <CameraPanel ref={camera} enabled={webcamEnabled} onDisable={() => setWebcamEnabled(false)} />
            <AudioRecorder mode={mode} webcamEnabled={webcamEnabled} disabled={loading || !sessionId} sessionId={sessionId}
              key={question?.id} question={question}
              onRecordingStart={() => camera.current?.begin()} onRecordingStop={() => camera.current?.end() ?? { enabled: false, gaze_ratio: null, head_pose_var: null, posture_score: null, away_events: null, slouch_events: null }}
              onBusyChange={setRecorderBusy}
              onResult={(response) => { setResult(response); setFromRecording(true); }} />
          </div>

          <aside className="rounded-3xl bg-white p-6 shadow-card sm:p-8">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-semibold text-slate-500">Your practice loop</p>
                <h2 className="mt-1 text-xl font-bold">Small steps. Stronger stories.</h2>
              </div>
              <div className="grid h-12 w-12 place-items-center rounded-2xl bg-teal-50 text-2xl">
                ↗
              </div>
            </div>
            <div className="mt-8 space-y-5">
              {[
                ["01", "Answer a focused question", "Practice out loud, at your pace."],
                ["02", "See evidence, not guesswork", "Connect feedback to moments in your answer."],
                ["03", "Build the skill that matters", "Get a useful next practice recommendation."],
              ].map(([number, title, detail]) => (
                <div className="flex gap-4" key={number}>
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-teal-50 text-xs font-bold text-accent">
                    {number}
                  </span>
                  <div>
                    <h3 className="font-semibold">{title}</h3>
                    <p className="mt-1 text-sm leading-6 text-slate-500">{detail}</p>
                  </div>
                </div>
              ))}
            </div>
          </aside>
        </section>)}

        {result && (
          <section className="mt-12 grid gap-6 lg:grid-cols-[1.2fr_0.8fr]">
            <article className="rounded-3xl bg-white p-6 shadow-card sm:p-8">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-sm font-semibold text-slate-500">{fromRecording ? "Recording received · simulated feedback" : "Sample answer feedback"}</p>
                  <h2 className="mt-1 text-2xl font-bold">Delivery scores</h2>
                </div>
                <span className="rounded-full bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800">
                  Simulated · not an ML result
                </span>
              </div>
              <div className="mt-6 h-72 w-full" role="img" aria-label="Bar chart showing simulated communication scores">
                <Suspense fallback={<p className="pt-24 text-center text-sm text-slate-500">Loading score chart…</p>}>
                  <ScoreChart data={chartData} />
                </Suspense>
              </div>
              <div className="mt-5 grid grid-cols-2 gap-3" aria-label="Camera scores">
                <p className="rounded-xl bg-canvas p-3">Eye contact: {result.webcam.enabled ? `${result.flags.includes("webcam_browser_estimates") ? "Browser estimate" : "Simulated"} ${result.scores.eye_contact}` : "Camera off"}</p>
                <p className="rounded-xl bg-canvas p-3">Posture: {result.webcam.enabled ? `${result.flags.includes("webcam_browser_estimates") ? "Browser estimate" : "Simulated"} ${result.scores.posture}` : "Camera off"}</p>
              </div>
              <h3 className="mt-5 font-semibold">{fromRecording ? "Recording transcript" : "Simulated sample transcript"}</h3>
              {fromRecording && <p className="mt-2 text-sm text-amber-800">Your recording was validated and deleted. Transcription is unavailable in mock mode. Scores and audio features are simulated, not analysis of your recording.</p>}
              <p className="mt-2 leading-7 text-slate-600">{result.transcript || "Transcription unavailable. No sample transcript has been assigned to your recording."}</p>
              <div className="mt-6 space-y-3">
                {result.explanations.map((item, index) => (
                  <div className="rounded-2xl bg-canvas p-4" key={`${item.feature}-${index}`}>
                    <div className="flex items-center justify-between gap-3">
                      <span className="font-semibold capitalize">{item.feature.replace(/_/g, " ")}</span>
                      <span className="text-xs font-medium text-slate-500">
                        {item.timestamp === null ? "No timestamp" : `${item.timestamp.toFixed(1)}s`}
                      </span>
                    </div>
                    <p className="mt-1 text-sm leading-6 text-slate-600">{item.text}</p>
                  </div>
                ))}
              </div>
            </article>

            <aside className="rounded-3xl bg-white p-6 shadow-card sm:p-8">
              <p className="text-sm font-semibold text-slate-500">Keep building</p>
              <h2 className="mt-1 text-2xl font-bold">Your next practice</h2>
              <p className="mt-3 text-slate-600">
                Focus on <span className="font-semibold text-ink">{result.adaptive.next_skill.replace(/_/g, " ")}</span>
                {" "}at difficulty {result.adaptive.next_difficulty}.
              </p>
              <div className="mt-6 rounded-2xl bg-teal-50 p-5">
                <p className="text-sm font-semibold text-accent">Recommended question</p>
                <p className="mt-2 font-medium capitalize text-ink">
                  {result.adaptive.next_question_type.replace(/_/g, " ")}
                </p>
              </div>
              <p className="mt-6 text-sm leading-6 text-slate-500">
                Webcam metrics: {result.webcam.enabled ? "on (simulated aggregates)" : "off"}
              </p>
              <p className="mt-5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs leading-5 text-amber-900">
                Scores and camera metrics are simulated. No trained speech or webcam
                models are used, and no video is uploaded.
              </p>
            </aside>
          </section>
        )}
      </div>
    </div>
  );
}
