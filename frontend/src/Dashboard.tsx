import { lazy, Suspense, useEffect, useState } from "react";
import { api, type Dashboard as DashboardData } from "./api";
import type { ScoreResponse } from "./types";
import { scoreLabel } from "./scoreLabels";
const Charts = lazy(() => import("./DashboardCharts"));
type Data = DashboardData & { streak: number; streak_timezone: string; demo_seconds: number; demo_view: boolean; weakest_skills: { skill: string; rating: number }[]; trends: Record<string, string | number | null>[] };

export default function Dashboard({ onDrill, onFeedback }: { onDrill: () => void; onFeedback: (result: ScoreResponse) => void }) {
  const [data, setData] = useState<Data | null>(null);
  const [camera, setCamera] = useState("all");
  const [view, setView] = useState("recordings");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true; setBusy(true); setError("");
    const query = new URLSearchParams();
    if (camera !== "all") query.set("camera", camera);
    if (view === "samples") query.set("include_demo", "true");
    if (view === "demo") query.set("demo", "true");
    void api<Data>(`/dashboard?${query}`).then((result) => { if (active) setData(result); }).catch((cause) => { if (active) setError(cause.message); }).finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [camera, view, revision]);
  async function seed() {
    setBusy(true); setError("");
    try { await api("/demo/seed", { method: "POST" }); setView("demo"); setRevision((value) => value + 1); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Demo data unavailable."); }
    finally { setBusy(false); }
  }
  return <section className="rounded-3xl border border-slate-200 bg-white p-5 shadow-card sm:p-8"><h1 className="text-3xl font-bold">Dashboard</h1>
    <p className="mt-3 text-slate-600">Saved practice for your anonymous browser identity. Recorded duration is real. Each result identifies simulated scores or model output; missing scores remain unavailable. Camera cards may use labelled local browser estimates.</p>
    <div className="mt-5 flex flex-wrap items-center gap-4"><label>Data view <select className="max-w-full rounded border bg-canvas p-2" aria-label="Data view" value={view} onChange={(event) => setView(event.target.value)}><option value="recordings">My recordings</option><option value="samples">My recordings and demo samples</option><option value="demo">Seeded demonstration profile</option></select></label><label>Camera filter <select className="rounded border bg-canvas p-2" value={camera} onChange={(event) => setCamera(event.target.value)}><option value="all">All sessions</option><option value="on">Camera on</option><option value="off">Camera off</option></select></label><button className="rounded-xl border px-4 py-2 disabled:opacity-50" disabled={busy} onClick={() => void seed()}>Load 12-session demo</button></div>
    {view === "demo" && <p className="mt-4 rounded-xl bg-amber-50 p-4 text-amber-900">Seeded demonstration data only. These sessions, trends and ratings are synthetic and do not affect your recordings or next drill.</p>}
    {view === "samples" && <p className="mt-3 text-sm text-amber-800">Includes explicitly labelled demo samples; sample duration is excluded from recorded practice time.</p>}
    {busy && <p className="mt-4">Loading saved practice…</p>}{error && <p role="alert" className="mt-4 text-red-800">{error}</p>}
    {data && <><div className="mt-6 grid grid-cols-2 gap-3 lg:grid-cols-4">{[[view === "demo" ? "Demo duration" : "Recorded practice", `${((view === "demo" ? data.demo_seconds : data.practice_seconds) / 60).toFixed(1)} min`], ["Sessions", data.sessions], ["Feedback results", data.answers.length], ["Current streak (UTC)", `${data.streak} days`]].map(([label, value]) => <div key={label} className="rounded-xl bg-canvas p-4"><p className="text-sm text-slate-600">{label}</p><p className="mt-1 text-2xl font-bold">{value}</p></div>)}</div>
      <p className="mt-4 font-semibold">{data.answers.length} feedback result{data.answers.length === 1 ? "" : "s"}</p>
      {data.answers.length ? <Suspense fallback={<p className="mt-5">Loading trend charts…</p>}><Charts trends={data.trends.map((entry) => ({ ...entry, date: new Date(String(entry.created_at)).toLocaleDateString() }))} ratings={data.skill_ratings} ratingBasis={data.skill_source === "measured" ? "rubric" : "topic_match"} /></Suspense> : <p className="mt-5 text-slate-600">No saved results yet. Record an answer, or switch data view to inspect demo samples.</p>}
      <section className="mt-6 rounded-2xl border border-slate-200 p-5"><h2 className="text-xl font-bold">Next practice</h2><p className="mt-2 text-sm text-slate-600">Weakest available {data.skill_source} ratings. The next drill uses your own history; demonstration data is separate.</p><ul className="mt-3 space-y-2">{data.weakest_skills.map((item) => <li key={item.skill}>{scoreLabel(item.skill, data.skill_source === "measured" ? "rubric" : "topic_match")}: {item.rating.toFixed(1)}</li>)}</ul><button className="mt-4 rounded-xl bg-accent px-5 py-3 font-semibold text-white" onClick={onDrill}>Start Drill</button></section>
      <h2 className="mt-6 text-xl font-bold">Session history</h2><div className="mt-3 overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr>{["Date", "Mode", "Camera", "Delivery", "Source", "Feedback"].map((label) => <th className="p-3" key={label}>{label}</th>)}</tr></thead><tbody>{data.answers.map((answer) => <tr key={answer.id} className="border-t border-slate-200"><td className="whitespace-nowrap p-3">{new Date(answer.created_at).toLocaleString()}</td><td className="p-3">{answer.response.mode.replace(/_/g, " ")}</td><td className="p-3">{answer.response.webcam.enabled ? "On" : "Off"}</td><td className="p-3">{answer.response.scores.delivery_overall ?? "Unavailable"}</td><td className="p-3">{answer.origin === "sample" ? "Demo sample" : (answer.response.simulated ? "Recording · simulated scores" : "Recording · model output")}</td><td className="p-3"><button className="font-semibold text-accent underline" onClick={() => onFeedback(answer.response)} aria-label={`Open feedback ${answer.id}`}>Open feedback</button></td></tr>)}</tbody></table></div>
    </>}
  </section>;
}
