import { useState } from "react";
import { api } from "./api";
import type { Question } from "./Interview";

type Prepared = { match: { score: number | null; matched_skills: string[]; missing_skills: string[]; supporting_lines: { skill: string; line: string }[] }; questions: Question[]; matcher_source: string; question_source: string; keyword_coverage_percent: number | null; resume_stored: boolean; notice: string };
type Props = { resume: string; setResume: (value: string) => void; job: string; setJob: (value: string) => void; onStart: (questions?: Question[]) => void };
export default function Resume({ resume, setResume, job, setJob, onStart }: Props) {
  const [save, setSave] = useState(false);
  const [allowLlm, setAllowLlm] = useState(false);
  const [prepared, setPrepared] = useState<Prepared | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function extract(file: File | undefined) {
    if (!file) return;
    setBusy(true); setError(""); setPrepared(null);
    try { const body = new FormData(); body.append("file", file); const data = await api<{ text: string }>("/resume/extract", { method: "POST", body }); setResume(data.text); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "PDF extraction failed."); }
    finally { setBusy(false); }
  }
  async function prepare() {
    setBusy(true); setError("");
    try { setPrepared(await api<Prepared>("/resume/prepare", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ resume_text: resume, jd_text: job, save, allow_llm: allowLlm }) })); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Resume preparation failed."); }
    finally { setBusy(false); }
  }
  return <section className="rounded-3xl border border-slate-200 bg-white p-6 sm:p-8"><h1 className="text-3xl font-bold">Resume Interview</h1>
    <p className="mt-3 text-slate-600">Upload a text PDF or paste your resume, review the extracted text, and prepare five grounded questions. The PDF is discarded after extraction. Full resume text is not saved unless you consent below. Submitted answers and their question text are saved as practice feedback.</p>
    <label className="mt-5 block font-semibold">PDF resume<input type="file" accept="application/pdf,.pdf" disabled={busy} className="mt-2 block max-w-full" onChange={(event) => void extract(event.target.files?.[0])} /></label>
    <label className="mt-6 block font-semibold">Resume text<textarea maxLength={30000} className="mt-2 block min-h-40 w-full rounded-xl border border-slate-200 bg-canvas p-3 font-normal" value={resume} onChange={(event) => { setResume(event.target.value); setPrepared(null); }} /></label>
    <label className="mt-5 block font-semibold">Job description<textarea maxLength={15000} className="mt-2 block min-h-32 w-full rounded-xl border border-slate-200 bg-canvas p-3 font-normal" value={job} onChange={(event) => { setJob(event.target.value); setPrepared(null); }} /></label>
    <label className="mt-4 flex items-start gap-3"><input type="checkbox" checked={save} onChange={(event) => setSave(event.target.checked)} />Save my full resume and job description in the local database</label>
    <label className="mt-3 flex items-start gap-3"><input type="checkbox" checked={allowLlm} onChange={(event) => setAllowLlm(event.target.checked)} />Allow sending this text to the configured LLM provider for tailored questions (otherwise use local generation)</label>
    <div className="mt-5 flex flex-wrap gap-3"><button className="rounded-xl bg-accent px-5 py-3 font-semibold text-white disabled:opacity-50" disabled={busy || resume.trim().length < 20 || job.trim().length < 10} onClick={() => void prepare()}>Prepare resume interview</button><button className="rounded-xl border px-5 py-3" onClick={() => onStart()}>Preview standard practice session</button></div>
    {busy && <p className="mt-4">Processing locally or preparing questions…</p>}{error && <p role="alert" className="mt-4 text-red-800">{error}</p>}
    {prepared && <section className="mt-6 rounded-2xl border border-slate-200 p-5"><h2 className="text-xl font-bold">Resume preparation</h2><p className="mt-3">{prepared.notice}</p><p className="mt-2">Match score: {prepared.match.score ?? "Unavailable · matcher not integrated"}</p>{prepared.keyword_coverage_percent !== null && <p>Keyword coverage proxy: {prepared.keyword_coverage_percent}%</p>}
      <p className="mt-3">Matched skills: {prepared.match.matched_skills.join(", ") || "None found in the local vocabulary"}</p><p className="mt-2">Missing skills: {prepared.match.missing_skills.join(", ") || "None found in the local vocabulary"}</p>
      <ul className="mt-3 space-y-2">{prepared.match.supporting_lines.map((item, index) => <li key={index}><strong>{item.skill}:</strong> {item.line}</li>)}</ul>
      <p className="mt-3 text-sm text-slate-600">Questions: {prepared.question_source.replace(/_/g, " ")} · Full resume {prepared.resume_stored ? "saved with consent" : "not saved"}</p><ol className="mt-3 list-inside list-decimal space-y-2">{prepared.questions.map((question) => <li key={question.id}>{question.question_text}</li>)}</ol>
      <button className="mt-5 rounded-xl bg-accent px-5 py-3 text-white" onClick={() => onStart(prepared.questions)}>Start Resume Interview</button></section>}
  </section>;
}
