import { useState } from "react";
import { api, resetIdentity } from "./api";
import { clearRecordings } from "./replay";

export default function PrivacyControls({ onDeleted }: { onDeleted: () => void }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  async function remove() {
    setBusy(true); setError(""); setMessage("");
    try {
      await api("/me/data", { method: "DELETE" });
      clearRecordings(); resetIdentity(); onDeleted();
      setMessage("Your saved sessions, answers, ratings, resumes and demo profile have been deleted.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Deletion failed. Please retry."); }
    finally { setBusy(false); }
  }
  return <div className="space-y-3 border-t border-slate-200 pt-5">
    <p>Delete all saved records for this browser's anonymous identity, including saved resumes and its demo profile. This cannot be undone. A new identity will be created for future practice.</p>
    <button type="button" className="rounded-xl border border-red-700 px-5 py-3 font-semibold text-red-700" disabled={busy} onClick={() => void remove()}>{busy ? "Deleting saved data…" : "Delete my data"}</button>
    {message && <p role="status">{message}</p>}{error && <p role="alert">{error}</p>}
  </div>;
}
