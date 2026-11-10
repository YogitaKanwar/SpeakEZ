import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { PracticeMode, ScoreResponse } from "./types";

export type Question = { id: string; question_text: string; target_skill: string; difficulty: number; category: string };
export const initialQuestion: Question = { id: "initial", question_text: "Tell me about yourself.", target_skill: "self_introduction", difficulty: 2, category: "introduction" };
type Props = { mode: PracticeMode; onQuestion: (question: Question) => void; result: ScoreResponse | null; plan?: Question[]; disabled?: boolean; deadline?: number; onRemaining?: (seconds: number) => void };

export default function Interview({ mode, onQuestion, result, plan, disabled = false, deadline, onRemaining }: Props) {
  const [questions, setQuestions] = useState<Question[]>(plan ?? [initialQuestion]);
  const [index, setIndex] = useState(0);
  const [source, setSource] = useState("Local question bank");
  const [role, setRole] = useState("");
  const [difficulty, setDifficulty] = useState(2);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [voice, setVoice] = useState("");
  const mounted = useRef(true);
  const loadedPlan = useRef("");
  const generation = useRef(0);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const count = mode === "drill_5" ? 1 : mode === "focus_15" ? 3 : 6;
  const [remaining, setRemaining] = useState(mode === "drill_5" ? 300 : mode === "focus_15" ? 900 : 1800);
  useEffect(() => {
    const end = deadline ?? Date.now() + (mode === "drill_5" ? 300 : mode === "focus_15" ? 900 : 1800) * 1000;
    const update = () => { const seconds = Math.max(0, Math.ceil((end - Date.now()) / 1000)); setRemaining(seconds); onRemaining?.(seconds); };
    update(); const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [mode, deadline, onRemaining]);
  async function generate() {
    const current = ++generation.current;
    setBusy(true); setError("");
    try {
      const data = await api<{ questions: Question[]; source: string }>("/interview/questions", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ role, difficulty, count }) });
      if (!mounted.current || current !== generation.current) return;
      setQuestions(data.questions); setIndex(0); onQuestion(data.questions[0]); setSource(data.source);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Question service unavailable."); }
    finally { if (mounted.current && current === generation.current) setBusy(false); }
  }
  useEffect(() => {
    const key = mode + (plan?.map((item) => item.id).join(",") ?? "");
    if (loadedPlan.current === key) return;
    loadedPlan.current = key;
    if (plan?.length) { setQuestions(plan); setIndex(0); onQuestion(plan[0]); setSource(plan[0].category === "retry" ? "same_question_retry" : "prepared_question_plan"); } else void generate();
  }, [mode, plan]);
  useEffect(() => {
    if (!("speechSynthesis" in window)) return;
    const update = () => setVoices(window.speechSynthesis.getVoices());
    update(); window.speechSynthesis.addEventListener("voiceschanged", update);
    return () => { window.speechSynthesis.removeEventListener("voiceschanged", update); window.speechSynthesis.cancel(); };
  }, []);
  function speak() {
    if (!("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(questions[index].question_text);
    utterance.voice = voices.find((item) => item.name === voice) ?? null;
    window.speechSynthesis.speak(utterance);
  }
  function select(next: number) { setIndex(next); onQuestion(questions[next]); window.speechSynthesis?.cancel(); }
  async function followup() {
    setBusy(true);
    try {
      const data = await api<{ question: Question; source: string }>("/interview/followup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question_text: questions[index].question_text, transcript: result?.transcript ?? "", difficulty }) });
      const updated = [...questions.slice(0, index + 1), { ...data.question, id: `followup-${Date.now()}` }, ...questions.slice(index + 1)];
      setQuestions(updated); setIndex(index + 1); onQuestion(updated[index + 1]); setSource(data.source);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Follow-up unavailable."); }
    finally { setBusy(false); }
  }
  return <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-5" aria-label="Interview questions">
    <h2 className="text-xl font-bold">Question {index + 1} of {questions.length}</h2>
    <p className="mt-2 text-sm text-slate-600">{source.replace(/_/g, " ")} · Session time left {Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, "0")}</p>
    <p className="mt-3 font-semibold">{questions[index]?.question_text}</p>
    <div className="mt-4 flex flex-wrap items-center gap-3"><label>Role <input value={role} maxLength={100} onChange={(event) => setRole(event.target.value)} className="max-w-48 rounded border bg-canvas p-2" /></label>
      <label>Difficulty <select className="rounded bg-canvas p-2" value={difficulty} onChange={(event) => setDifficulty(Number(event.target.value))}>{[1, 2, 3, 4, 5].map((level) => <option key={level}>{level}</option>)}</select></label>
      <button className="rounded border p-2" disabled={busy || disabled || plan?.[0]?.category === "retry"} onClick={() => void generate()}>Generate questions</button></div>
    <div className="mt-4 flex flex-wrap gap-3"><button className="rounded border p-2" disabled={index === 0 || busy || disabled} onClick={() => select(index - 1)}>Previous question</button><button className="rounded border p-2" disabled={index === questions.length - 1 || busy || disabled || remaining === 0} onClick={() => select(index + 1)}>Next question</button>{mode === "full_30" && <button className="rounded border p-2" disabled={busy || disabled || questions.length >= 12 || plan?.[0]?.category === "retry"} onClick={() => void followup()}>Ask follow-up</button>}</div>
    {"speechSynthesis" in window ? <div className="mt-4 flex flex-wrap gap-3"><label>Voice <select className="max-w-48 rounded bg-canvas p-2" value={voice} onChange={(event) => setVoice(event.target.value)}><option value="">Browser default</option>{voices.map((item) => <option key={item.name}>{item.name}</option>)}</select></label><button className="rounded border p-2" onClick={speak}>Speak / Replay question</button><button className="rounded border p-2" onClick={() => window.speechSynthesis.pause()}>Pause speech</button><button className="rounded border p-2" onClick={() => window.speechSynthesis.resume()}>Resume speech</button></div> : <p>Speech is unavailable in this browser; use the question text above.</p>}
    {busy && <p className="mt-3">Preparing questions…</p>}{error && <p role="alert" className="mt-3 text-red-800">{error}</p>}
  </section>;
}
