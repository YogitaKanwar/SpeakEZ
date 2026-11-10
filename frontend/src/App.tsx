import { useEffect, useState } from "react";
import { BrowserRouter, Link, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import Practice, { modes } from "./Practice";
import type { PracticeMode, ScoreResponse } from "./types";

const button = "inline-flex items-center justify-center rounded-xl bg-accent px-5 py-3 font-semibold text-white hover:bg-teal-800";
const card = "rounded-3xl border border-slate-200 bg-white p-6 shadow-card sm:p-8";
const navigation = [["/", "Home"], ["/modes", "Mode Select"], ["/session", "Session"],
  ["/feedback", "Feedback"], ["/resume", "Resume"], ["/dashboard", "Dashboard"], ["/privacy", "Privacy"]];

function Shell() {
  const navigate = useNavigate();
  const location = useLocation();
  const [mode, setMode] = useState<PracticeMode>("drill_5");
  const [webcamEnabled, setWebcamEnabled] = useState(false);
  const [draftCamera, setDraftCamera] = useState(false);
  const [sessionKey, setSessionKey] = useState(0);
  const [result, setResultState] = useState<ScoreResponse | null>(null);
  const [fromRecording, setFromRecording] = useState(false);
  const [history, setHistory] = useState<ScoreResponse[]>([]);
  const [resume, setResume] = useState("");
  const [job, setJob] = useState("");
  const [dark, setDark] = useState(() => {
    try { return localStorage.getItem("speakez-theme") === "dark"; } catch { return false; }
  });

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    try { localStorage.setItem("speakez-theme", dark ? "dark" : "light"); } catch { /* Optional preference. */ }
  }, [dark]);
  useEffect(() => { window.scrollTo(0, 0); document.title = `${navigation.find(([path]) => path === location.pathname)?.[1] ?? "Page not found"} · SpeakEZ`; }, [location.pathname]);

  function setResult(value: ScoreResponse) {
    setResultState(value);
    setHistory((previous) => [value, ...previous].slice(0, 20));
  }
  function start(selected: PracticeMode, camera = false) {
    setMode(selected);
    setWebcamEnabled(camera);
    setDraftCamera(false);
    setResultState(null);
    setFromRecording(false);
    setSessionKey((key) => key + 1);
    navigate("/session");
  }
  const practiceProps = { mode, setMode, webcamEnabled, setWebcamEnabled, result, setResult, fromRecording, setFromRecording };

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <a href="#main-content" className="skip-link">Skip to content</a>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto max-w-6xl px-5 py-5 sm:px-8">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Link to="/" className="flex items-center gap-3 text-xl font-bold"><span className="grid h-10 w-10 place-items-center rounded-2xl bg-accent text-white">S</span>SpeakEZ</Link>
            <button type="button" className="rounded-xl border border-slate-200 px-4 py-2" aria-pressed={dark} onClick={() => setDark(!dark)}>{dark ? "Light mode" : "Dark mode"}</button>
          </div>
          <nav aria-label="Main navigation" className="mt-4 flex flex-wrap gap-2">
            {navigation.map(([path, label]) => <NavLink key={path} to={path} end={path === "/"}
              className={({ isActive }) => `rounded-xl px-3 py-2 text-sm font-semibold ${isActive ? "bg-accent text-white" : "text-slate-600 hover:bg-teal-50"}`}>{label}</NavLink>)}
          </nav>
        </div>
      </header>
      <main id="main-content" className="mx-auto max-w-6xl px-5 py-8 sm:px-8 sm:py-12">
        <Routes>
          <Route path="/" element={
            <section className={`${card} max-w-4xl`}>
              <p className="text-sm font-bold uppercase tracking-widest text-accent">Practice with purpose</p>
              <h1 className="mt-4 text-4xl font-bold leading-tight sm:text-5xl">Make your next answer your best one.</h1>
              <p className="mt-5 max-w-2xl text-lg leading-8 text-slate-600">Practise out loud, replay your answer, and explore clear feedback. Recording is real; coaching scores are currently simulated.</p>
              <div className="mt-8 flex flex-wrap gap-3">
                <button type="button" className={button} onClick={() => start("drill_5")}>5-minute Daily Drill</button>
                <Link to="/modes" className="rounded-xl border border-accent px-5 py-3 font-semibold text-accent" onClick={() => setDraftCamera(false)}>Start Practice</Link>
              </div>
              <p className="mt-5 text-sm text-slate-600">Microphone access is requested only when you press Start recording. Camera is off by default for every new session.</p>
            </section>
          } />
          <Route path="/modes" element={
            <section className={card}>
              <h1 className="text-3xl font-bold">Choose your practice mode</h1>
              <div className="mt-6 grid gap-4 md:grid-cols-3">
                {modes.map((item) => <button type="button" key={item.id} aria-pressed={mode === item.id}
                  className={`rounded-2xl border p-5 text-left ${mode === item.id ? "border-accent ring-1 ring-accent" : "border-slate-200"}`} onClick={() => setMode(item.id)}>
                  <span className="block text-lg font-bold">{item.name}</span><span className="mt-2 block text-sm text-slate-600">{item.detail}{item.id === "full_30" ? " with follow-ups" : item.id === "drill_5" ? " · targeted practice" : ""}</span>
                </button>)}
              </div>
              <div className="mt-6 rounded-2xl border border-slate-200 p-5" aria-labelledby="camera-consent">
                <h2 id="camera-consent" className="font-bold">Camera consent for this session</h2>
                <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-600">Video is processed only in your browser and is never uploaded. Only summary numbers may be sent for feedback. You can turn the camera option off at any time. Your choice is held in app memory for the current session only. This build uses simulated camera metrics and does not open your webcam.</p>
                <label className="mt-4 flex items-center gap-3"><input type="checkbox" checked={draftCamera} onChange={(event) => setDraftCamera(event.target.checked)} />Enable camera for this session</label>
              </div>
              <div className="mt-6 flex flex-wrap gap-3"><button type="button" className={button} onClick={() => start(mode, draftCamera)}>Start selected session</button><Link to="/resume" className="rounded-xl border border-accent px-5 py-3 font-semibold text-accent">Resume Interview</Link></div>
              <p className="mt-5 text-sm text-slate-600">Full multi-question interviews and follow-ups are not connected yet. This preview records one standard question at a time.</p>
            </section>
          } />
          <Route path="/session" element={<>
            <p className="mb-5 text-sm text-slate-600">Current mode: {modes.find((item) => item.id === mode)?.name} · Camera {webcamEnabled ? "on (simulated)" : "off"}. Leaving this page discards unsubmitted browser audio.</p>
            <Practice key={sessionKey} view="session" {...practiceProps} />
            <div className="mt-6 flex flex-wrap gap-4">{result && <Link className={button} to="/feedback">Open Feedback</Link>}
              <button type="button" className="rounded-xl border border-slate-200 px-5 py-3" onClick={() => { setWebcamEnabled(false); setDraftCamera(false); setSessionKey((key) => key + 1); navigate("/modes"); }}>End session</button></div>
          </>} />
          <Route path="/feedback" element={<>
            <h1 className="text-3xl font-bold">Feedback</h1>
            {result ? <><Practice view="feedback" {...practiceProps} /><Link className={`${button} mt-6`} to="/session">Return to Session</Link></> :
              <div className={`${card} mt-6`}><p>No feedback yet. Record an answer or try a clearly labelled mock sample.</p><Link className={`${button} mt-5`} to="/session">Go to Session</Link></div>}
          </>} />
          <Route path="/resume" element={<section className={card}>
            <h1 className="text-3xl font-bold">Resume Interview</h1>
            <p className="mt-3 text-slate-600">Resume matching and tailored questions are not connected yet. Draft text stays in this tab's memory and is never submitted. You can preview a standard practice session below.</p>
            <label className="mt-6 block font-semibold">Resume text<textarea className="mt-2 block min-h-40 w-full rounded-xl border border-slate-200 bg-canvas p-3 font-normal" value={resume} onChange={(event) => setResume(event.target.value)} /></label>
            <label className="mt-5 block font-semibold">Job description<textarea className="mt-2 block min-h-32 w-full rounded-xl border border-slate-200 bg-canvas p-3 font-normal" value={job} onChange={(event) => setJob(event.target.value)} /></label>
            <button className={`${button} mt-6`} type="button" onClick={() => start("focus_15")}>Preview standard practice session</button>
          </section>} />
          <Route path="/dashboard" element={<section className={card}>
            <h1 className="text-3xl font-bold">Dashboard</h1>
            <p className="mt-3 text-slate-600">This tab's demo results only. Saved history and progress trends are not available yet.</p>
            {history.length ? <><p className="mt-6 text-xl font-semibold">{history.length} feedback result{history.length === 1 ? "" : "s"}</p><ul className="mt-4 space-y-3">{history.map((item, index) => <li key={`${item.answer_id}-${index}`} className="rounded-xl border border-slate-200 p-4"><button type="button" className="text-left font-semibold text-accent" onClick={() => { setResultState(item); setFromRecording(item.flags.includes("audio_analysis_unavailable")); navigate("/feedback"); }}>{item.mode.replace(/_/g, " ")} · {item.scores.delivery_overall} simulated delivery · Camera {item.webcam.enabled ? "on (simulated)" : "off"}</button></li>)}</ul></> : <p className="mt-6">No results in this tab yet. Start a practice session to see feedback here.</p>}
            <button type="button" className={`${button} mt-6`} onClick={() => start("drill_5")}>Start Drill</button>
          </section>} />
          <Route path="/privacy" element={<section className={`${card} space-y-5`}>
            <h1 className="text-3xl font-bold">Privacy</h1>
            <p>Audio is captured only after microphone permission and Start recording. It leaves the browser only when you submit. The backend converts it locally and deletes the uploaded and converted files after processing, including on errors.</p>
            <p>Video never leaves the browser. Camera consent is optional and applies to the current session only; turn it off at any time in Session. Webcam metrics are currently simulated, so this build does not request camera permission or capture video. Later camera processing may send summary numbers only.</p>
            <p>Scores and audio features are simulated. Newly recorded audio has no transcript because transcription is not connected yet.</p>
            <p>Feedback history and resume drafts live in this tab's memory and clear on reload. Only your light/dark preference is saved locally. No database or external ML service is connected in this build.</p>
            <button type="button" className="rounded-xl border border-accent px-5 py-3 font-semibold text-accent" onClick={() => { setHistory([]); setResultState(null); setResume(""); setJob(""); setWebcamEnabled(false); setDraftCamera(false); setSessionKey((key) => key + 1); }}>Clear this tab's practice data</button>
          </section>} />
          <Route path="*" element={<section className={card}><h1 className="text-3xl font-bold">Page not found</h1><Link className={`${button} mt-6`} to="/">Return Home</Link></section>} />
        </Routes>
      </main>
      <footer className="mx-auto max-w-6xl px-5 pb-8 text-sm text-slate-600 sm:px-8">SpeakEZ · Real recording, simulated coaching · <Link to="/privacy" className="underline">Privacy details</Link></footer>
    </div>
  );
}

export default function App() { return <BrowserRouter><Shell /></BrowserRouter>; }
