import { useEffect, useRef, useState } from "react";
import CameraPanel, { type CameraHandle } from "./CameraPanel";

export default function Capture() {
  const camera = useRef<CameraHandle>(null);
  const [enabled, setEnabled] = useState(false);
  const [label, setLabel] = useState("look_camera");
  const [lighting, setLighting] = useState("bright");
  const [filename, setFilename] = useState("");
  const [status, setStatus] = useState("Enable local camera and complete calibration before capturing.");
  const [busy, setBusy] = useState(false);
  const [csv, setCsv] = useState("");
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  function capture() {
    if (!camera.current?.ready()) { setStatus("Complete the three-second calibration first."); return; }
    setBusy(true); setCsv(""); camera.current.begin(); setStatus("Capturing 25 seconds of features; no video is recorded.");
    timer.current = window.setTimeout(() => { camera.current?.end(); setCsv(camera.current?.csv(label) ?? ""); setFilename(`speakez-${lighting}-${label}-${Date.now()}.csv`); setBusy(false); setStatus("Feature CSV ready for download."); }, 25000);
  }
  function download() {
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    const anchor = document.createElement("a"); anchor.href = url; anchor.download = filename; anchor.click(); URL.revokeObjectURL(url);
  }
  return <section className="rounded-3xl bg-white p-6"><h1 className="text-3xl font-bold">Capture Mode</h1><p className="mt-3">Training features only. Raw video stays in this browser, is never recorded, and is never uploaded. The CSV contains one row per second and your selected behaviour label.</p>
    <label className="mt-5 flex gap-3"><input type="checkbox" checked={enabled} onChange={(event) => { setEnabled(event.target.checked); if (!event.target.checked) { window.clearTimeout(timer.current); setBusy(false); setCsv(""); } }} />Consent to local camera processing</label>
    <CameraPanel ref={camera} enabled={enabled} onDisable={() => setEnabled(false)} />
    <label className="mt-4 block">Behaviour label<select value={label} disabled={busy} onChange={(event) => setLabel(event.target.value)} className="ml-3 rounded border p-2 text-ink bg-canvas">{["look_camera", "look_down", "look_side", "head_turned", "upright", "slouch", "glances"].map((item) => <option key={item}>{item}</option>)}</select></label>
    <label className="mt-4 block">Lighting<select value={lighting} disabled={busy} onChange={(event) => setLighting(event.target.value)} className="ml-3 rounded border p-2 text-ink bg-canvas"><option value="bright">Bright / even</option><option value="dim">Dim</option></select></label>
    <p className="mt-3 text-sm text-slate-600">Capture all seven behaviours in each lighting condition (14 CSVs per person). Keep the laptop position fixed and recalibrate after changing the lighting.</p>
    <p className="mt-4" role="status">{status}</p><button className="mt-4 rounded-xl bg-accent p-3 text-white disabled:opacity-50" disabled={!enabled || busy} onClick={capture}>Capture 25 seconds</button>
    {csv && <button className="ml-3 rounded-xl border p-3" onClick={download}>Download feature CSV</button>}
  </section>;
}
