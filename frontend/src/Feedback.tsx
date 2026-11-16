import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { recordingUrl } from "./replay";
import type { ContentFeedback, ScoreResponse } from "./types";
import { scoreLabel } from "./scoreLabels";
import Comparison from "./Comparison";
const ScoreChart = lazy(() => import("./ScoreChart"));
const scoreNames = { fluency: "Fluency", prosody: "Prosody", disfluency: "Disfluency", relevance: "Relevance", structure: "Structure", delivery_overall: "Overall delivery" };
type Structure = ContentFeedback;

export default function Feedback({ result, fromRecording, onRetry }: { result: ScoreResponse; fromRecording: boolean; onRetry?: () => void }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [selected, setSelected] = useState("");
  const [structure, setStructure] = useState<Structure | null>(null);
  const pending = useRef<{ key: string; request: Promise<Structure> } | null>(null);
  const source = recordingUrl(result.answer_id);
  const browserCamera = result.flags.includes("webcam_browser_estimates");
  const data = Object.entries(scoreNames).map(([key, name]) => ({ name: key === "relevance" ? scoreLabel(key, result.relevance_basis) : name, score: result.scores[key as keyof typeof scoreNames] }));
  const events = [
    ...result.filler_events.map((event) => ({ ...event, kind: "Filler", label: event.word })),
    ...result.pause_events.map((event) => ({ ...event, kind: "Pause", label: `${(event.end - event.start).toFixed(1)} seconds` })),
    ...(result.webcam.away_events ?? []).map((event) => ({ ...event, kind: "Looking away", label: "Browser camera estimate" })),
    ...(result.webcam.slouch_events ?? []).map((event) => ({ ...event, kind: "Slouch", label: "Browser posture estimate" })),
  ].filter((event) => event.start >= 0 && event.end > event.start && event.end <= result.duration_sec).sort((left, right) => left.start - right.start);
  useEffect(() => {
    let active = true;
    setStructure(result.content_feedback ?? null);
    if (result.content_feedback) return;
    if (!result.transcript.trim()) return;
    if (pending.current?.key !== result.answer_id) pending.current = { key: result.answer_id,
      request: api<Structure>("/interview/structure", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ transcript: result.transcript, question_text: result.question_text }) }) };
    void pending.current.request.then((value) => { if (active) setStructure(value); }).catch(() => { if (active) setStructure({ source: "unavailable", prep: [], star: [], score: null, reasons: ["Structure service unavailable. Try again later."] }); });
    return () => { active = false; };
  }, [result.answer_id, result.transcript, result.question_text, result.content_feedback]);
  function seek(time: number, label: string) {
    if (!audio.current || !source) return;
    const duration = Number.isFinite(audio.current.duration) ? audio.current.duration : result.duration_sec;
    audio.current.currentTime = Math.max(0, Math.min(time, duration));
    setSelected(label + ` at ${time.toFixed(2)} seconds. ` + (result.explanations.find((item) => item.timestamp !== null && Math.abs(item.timestamp - time) < .3)?.text ?? "Review this moment in your recording."));
  }
  return <section className="mt-8 space-y-6" aria-label="Answer feedback">
    <Comparison answerId={result.answer_id} />
    <div className="rounded-3xl bg-white p-6 shadow-card sm:p-8">
      <p className="text-sm text-slate-600">{fromRecording ? `Recording received · ${result.simulated ? "simulated feedback" : "model feedback"}` : "Sample answer feedback"}</p>
      <h2 className="mt-1 text-2xl font-bold">Delivery scores</h2>
      <p className="mt-3 text-sm text-amber-800">{result.simulated ? "Simulated speech scores · not trained-model analysis" : "Measured model output"}{browserCamera ? " · camera cards use local browser estimates" : ""}</p>
      {result.flags.includes("silent_or_near_silent_audio") && <p className="mt-3 rounded-xl bg-amber-50 p-3">The recording is silent or very quiet. Check your microphone and record again; displayed scores should not be treated as evidence of speech quality.</p>}
      {result.flags.some((flag) => ["non_english_audio", "unsupported_language"].includes(flag)) && <p className="mt-3 rounded-xl bg-amber-50 p-3">This analysis supports English speech. Scores for other languages may be unreliable; try an English answer.</p>}
      {!result.simulated && result.flags.some((flag) => ["disfluency_heuristic", "adaptive_fallback", "unavailable_fusion"].includes(flag)) && <p className="mt-3 text-sm text-slate-600">Some outputs use labelled heuristics or fallbacks. A trained multimodal delivery model has not been verified for this response.</p>}
      {result.flags.includes("say_vs_show_mismatch") && <p className="mt-3 rounded-xl bg-amber-50 p-3">Spoken and visual delivery signals differ. Review the timestamped evidence.</p>}
      <div className="mt-5 grid grid-cols-2 gap-3 md:grid-cols-3">{data.map((item) => <div key={item.name} className="rounded-xl bg-canvas p-4"><p className="text-sm text-slate-600">{item.name}</p><p className="mt-1 text-2xl font-bold">{item.score?.toFixed(0) ?? "Unavailable"}</p></div>)}</div>
      {result.relevance_basis !== "rubric" && <p className="mt-3 text-sm text-slate-600">Topic match measures similarity to the question. No LLM relevance rubric was used.</p>}
      {result.content_feedback?.relevance_rubric_reason && <p className="mt-3 text-sm text-slate-600">LLM relevance rubric ({result.content_feedback.relevance_rubric_score}/100): {result.content_feedback.relevance_rubric_reason}</p>}
      <div className="mt-5 h-72" role="img" aria-label={`Bar chart showing ${result.simulated ? "simulated" : "measured"} communication scores`}><Suspense fallback={<p>Loading score chart…</p>}><ScoreChart data={data} /></Suspense></div>
      <div className="mt-4 grid gap-3 sm:grid-cols-2"><p className="rounded-xl bg-canvas p-3">Eye contact: {result.webcam.enabled ? `${browserCamera ? "Browser estimate" : result.simulated ? "Simulated" : "Model estimate"} ${result.scores.eye_contact}` : "Camera off"}</p><p className="rounded-xl bg-canvas p-3">Posture: {result.webcam.enabled ? result.scores.posture === null ? "Unavailable — posture was not calibrated" : `${browserCamera ? "Browser estimate" : result.simulated ? "Simulated" : "Model estimate"} ${result.scores.posture}` : "Camera off"}</p></div>
      <div className="mt-4 flex flex-wrap gap-3">{(["vocal_assertiveness", "vocal_energy"] as const).map((key) => result.scores[key] !== null && <p key={key} className="rounded-xl border p-3" title="A vocal-pattern proxy, not a personality, competence or psychological assessment. Simulated until the actual model is integrated.">{key.replace(/_/g, " ")} proxy: {result.scores[key]} · {result.simulated ? "simulated" : "model estimate"}</p>)}</div>
    </div>
    <div className="rounded-3xl bg-white p-6 shadow-card sm:p-8"><h2 className="text-xl font-bold">Replay and evidence</h2>
      {source ? <audio ref={audio} aria-label="Feedback replay" controls className="mt-4 w-full" src={source} preload="metadata" /> : <p className="mt-3 text-slate-600">Audio is not retained after reload. Saved feedback remains available; replay requires this tab's original recording.</p>}
      <p className="mt-3 text-sm text-slate-600">{fromRecording ? "Recording transcript" : "Simulated sample transcript"}. {result.flags.includes("audio_analysis_unavailable") ? "Speech transcription and speech events are unavailable; no sample transcript is assigned to your audio." : result.simulated ? "Speech evidence below is simulated." : "Timestamped evidence from the processor."}</p>
      <div className="mt-4 rounded-xl border border-slate-200 p-4" aria-label="Replay timeline"><div className="h-2 rounded bg-accent" />
        <div className="mt-4 flex flex-wrap gap-2">{events.map((event, index) => <button type="button" key={`${event.kind}-${index}`} disabled={!source} className="rounded-lg border px-3 py-2 text-sm disabled:opacity-50" style={{ borderColor: event.kind === "Filler" ? "#c67b14" : event.kind === "Pause" ? "#5485d5" : "#0f766e" }} onClick={() => seek(event.start, `${event.kind}: ${event.label}`)} aria-label={`${event.kind} at ${event.start.toFixed(2)} seconds`}>{event.kind} · {event.start.toFixed(1)}s</button>)}</div>
        {!events.length && <p className="mt-3 text-sm text-slate-600">No timestamped events are available for this answer.</p>}
      </div>{selected && <p className="mt-3 rounded-xl bg-canvas p-3" role="status">{selected}</p>}
      <h3 className="mt-5 font-bold">Transcript</h3><p className="mt-3 leading-8">{result.words.length ? result.words.map((word, index) => {
        const filler = result.filler_events.some((event) => word.start >= event.start && word.end <= event.end);
        const pauses = result.pause_events.filter((event) => event.start >= word.end - .001 && event.end <= (result.words[index + 1]?.start ?? result.duration_sec) + .001);
        return <span key={index}>{filler ? <mark className="rounded bg-amber-50 px-1 text-amber-900" title={`Filler at ${word.start.toFixed(1)}s`}>{word.word}</mark> : word.word}{" "}{pauses.map((pause) => <span className="text-sm text-accent" key={pause.start}>[Pause {(pause.end - pause.start).toFixed(1)}s] </span>)}</span>;
      }) : result.transcript || "Transcription unavailable. No sample transcript has been assigned to your recording."}</p>
      <h3 className="mt-6 font-bold">Top feedback reasons</h3>{result.explanations.slice(0, 3).map((item, index) => <p className="mt-3 rounded-xl bg-canvas p-4" key={index}>{item.timestamp === null ? "" : `${item.timestamp.toFixed(1)}s · `}{item.text}</p>)}{!result.explanations.length && <p className="mt-3 text-slate-600">Speech explanations are unavailable until the actual processing/scoring modules are integrated.</p>}
    </div>
    <div className="rounded-3xl bg-white p-6 shadow-card sm:p-8"><h2 className="text-xl font-bold">PREP and STAR</h2><p className="mt-2 text-sm text-slate-600">{structure?.source.replace(/_/g, " ") ?? (result.transcript ? "Preparing checklist…" : "Unavailable · no transcript")}. Checklists do not replace a trained structure score.</p>
      {structure && <div className="mt-4 grid gap-5 sm:grid-cols-2">{(["prep", "star"] as const).map((kind) => <div key={kind}><h3 className="font-bold uppercase">{kind}</h3><ul className="mt-2 space-y-2">{structure[kind].map((check) => <li key={check.name}>{check.present ? "✓" : "—"} {check.name}<p className="text-sm text-slate-600">{check.evidence}</p></li>)}</ul></div>)}</div>}
      <p className="mt-5">Next practice: {result.adaptive.next_skill.replace(/_/g, " ")} · difficulty {result.adaptive.next_difficulty}. {result.simulated ? "Simulated recommendation." : "Model recommendation."}</p>
      {onRetry && <button type="button" className="mt-5 rounded-xl bg-accent px-5 py-3 font-semibold text-white" onClick={onRetry}>Try Again · same question</button>}
    </div>
  </section>;
}
