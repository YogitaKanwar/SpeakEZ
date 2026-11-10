import { useEffect, useRef, useState } from "react";
import type { PracticeMode } from "./types";
import type { ScoreResponse } from "./types";
import AudioRecorder from "./AudioRecorder";
import { authHeaders } from "./api";
import CameraPanel, { type CameraHandle } from "./CameraPanel";
import type { Question } from "./Interview";

import Feedback from "./Feedback";

export const modes: { id: PracticeMode; name: string; detail: string }[] = [
  { id: "drill_5", name: "Daily Drill", detail: "5 min · one question" },
  { id: "focus_15", name: "Focus", detail: "15 min · three questions" },
  { id: "full_30", name: "Full Mock", detail: "30 min · six questions" },
];

type Props = {
  setupBusy?: boolean;
  retryOf?: string;
  remainingSeconds?: number;
  onBusyChange?: (busy: boolean) => void;
  question?: Question;
  sessionId?: string;
  onRetry?: () => void;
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
  result, setResult, fromRecording, setFromRecording, sessionId, question, onRetry, retryOf, remainingSeconds, onBusyChange, setupBusy = false }: Props) {
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [recorderBusy, setRecorderBusy] = useState(false);
  const mounted = useRef(true);
  const sampleController = useRef<AbortController | null>(null);
  const camera = useRef<CameraHandle>(null);
  useEffect(() => { onBusyChange?.(recorderBusy || loading); }, [recorderBusy, loading, onBusyChange]);
  useEffect(() => () => onBusyChange?.(false), [onBusyChange]);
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
                  disabled={recorderBusy || loading || setupBusy || !sessionId}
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
                disabled={loading || recorderBusy || !sessionId || setupBusy}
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
            <AudioRecorder mode={mode} webcamEnabled={webcamEnabled} disabled={loading || !sessionId || setupBusy || remainingSeconds === 0} sessionId={sessionId} retryOf={retryOf} remainingSeconds={remainingSeconds}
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

        {result && <Feedback result={result} fromRecording={fromRecording} onRetry={onRetry} />}
      </div>
    </div>
  );
}
