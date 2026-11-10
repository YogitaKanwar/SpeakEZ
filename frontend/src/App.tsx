import { lazy, Suspense, useState } from "react";
import type { PracticeMode } from "./types";
import type { ScoreResponse } from "./types";
import AudioRecorder from "./AudioRecorder";

const ScoreChart = lazy(() => import("./ScoreChart"));

const modes: { id: PracticeMode; name: string; detail: string }[] = [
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

export default function App() {
  const [mode, setMode] = useState<PracticeMode>("drill_5");
  const [webcamEnabled, setWebcamEnabled] = useState(false);
  const [result, setResult] = useState<ScoreResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [recorderBusy, setRecorderBusy] = useState(false);
  const [fromRecording, setFromRecording] = useState(false);

  async function runSample() {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch("/api/score", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode,
          webcam_enabled: webcamEnabled,
        }),
      });
      if (!response.ok) {
        throw new Error(`Scoring request failed (${response.status}): ${await response.text()}`);
      }
      setResult((await response.json()) as ScoreResponse);
      setFromRecording(false);
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "The scoring request failed for an unknown reason.",
      );
    } finally {
      setLoading(false);
    }
  }

  const chartData = result
    ? Object.entries(result.scores)
        .filter((entry): entry is [string, number] => entry[0] in scoreNames && entry[1] !== null)
        .map(([key, value]) => ({ name: scoreNames[key], score: value }))
    : [];

  return (
    <main className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-slate-200/80 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-5 py-5 sm:px-8">
          <a className="flex items-center gap-3 font-bold tracking-tight" href="/">
            <span className="grid h-10 w-10 place-items-center rounded-2xl bg-accent text-lg text-white">
              S
            </span>
            <span className="text-xl">SpeakEZ</span>
          </a>
          <span className="rounded-full bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800">
            Simulated coaching · real audio recording
          </span>
        </div>
      </header>

      <div className="mx-auto max-w-6xl px-5 py-10 sm:px-8 sm:py-14">
        <section className="grid gap-10 lg:grid-cols-[1.05fr_0.95fr] lg:items-center">
          <div>
            <p className="mb-4 text-sm font-bold uppercase tracking-[0.18em] text-accent">
              Practice with purpose
            </p>
            <h1 className="max-w-xl text-4xl font-bold leading-tight tracking-tight sm:text-5xl">
              Make your next answer your best one.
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
                  disabled={recorderBusy || loading}
                  className="h-4 w-4 accent-accent"
                  onChange={(event) => setWebcamEnabled(event.target.checked)}
                  type="checkbox"
                />
                Include simulated webcam aggregates
              </label>
              <button
                className="rounded-xl bg-accent px-5 py-3 font-semibold text-white shadow-card transition hover:bg-violet-700 disabled:cursor-wait disabled:opacity-60"
                disabled={loading || recorderBusy}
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
            <AudioRecorder mode={mode} webcamEnabled={webcamEnabled} disabled={loading}
              onBusyChange={setRecorderBusy}
              onResult={(response) => { setResult(response); setFromRecording(true); }} />
          </div>

          <aside className="rounded-3xl bg-white p-6 shadow-card sm:p-8">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-semibold text-slate-500">Your practice loop</p>
                <h2 className="mt-1 text-xl font-bold">Small steps. Stronger stories.</h2>
              </div>
              <div className="grid h-12 w-12 place-items-center rounded-2xl bg-violet-50 text-2xl">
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
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-violet-50 text-xs font-bold text-accent">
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
        </section>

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
              <h3 className="mt-5 font-semibold">Simulated sample transcript</h3>
              {fromRecording && <p className="mt-2 text-sm text-amber-800">Your recording was validated and deleted. This sample transcript and these scores are mock output, not analysis of your recording.</p>}
              <p className="mt-2 leading-7 text-slate-600">{result.transcript}</p>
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
              <div className="mt-6 rounded-2xl bg-violet-50 p-5">
                <p className="text-sm font-semibold text-accent">Recommended question</p>
                <p className="mt-2 font-medium capitalize text-ink">
                  {result.adaptive.next_question_type.replace(/_/g, " ")}
                </p>
              </div>
              <p className="mt-6 text-sm leading-6 text-slate-500">
                Webcam metrics: {result.webcam.enabled ? "on (simulated aggregates)" : "off"}
              </p>
              <p className="mt-5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs leading-5 text-amber-900">
                This B1 sample is deterministic mock data. No trained speech or webcam
                models are used, and no video is uploaded.
              </p>
            </aside>
          </section>
        )}
      </div>
    </main>
  );
}
