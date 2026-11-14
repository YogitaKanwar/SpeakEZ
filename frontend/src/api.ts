import type { PracticeMode, ScoreResponse } from "./types";

let memoryId: string = crypto.randomUUID();
let memoryToken = "";
let identityPromise: Promise<void> | null = null;
export function userId(): string {
  try {
    const saved = localStorage.getItem("speakez-user");
    if (saved) return saved;
    localStorage.setItem("speakez-user", memoryId);
  } catch { /* Tab-only identity when browser storage is blocked. */ }
  return memoryId;
}
export function authHeaders(): Record<string, string> {
  try { memoryToken = localStorage.getItem("speakez-token") ?? memoryToken; } catch { /* Memory-only identity. */ }
  return { "X-User-ID": userId(), ...(memoryToken ? { "X-User-Token": memoryToken } : {}) };
}
async function ensureIdentity() {
  if (authHeaders()["X-User-Token"]) return;
  identityPromise ??= (async () => {
    const response = await fetch("/identity", { method: "POST", headers: { "X-User-ID": userId() } });
    if (!response.ok) throw new Error("Could not create an anonymous identity. Please retry.");
    const identity = await response.json() as { user_id: string; token: string };
    memoryId = identity.user_id; memoryToken = identity.token;
    try { localStorage.setItem("speakez-user", memoryId); localStorage.setItem("speakez-token", memoryToken); } catch { /* Memory-only identity. */ }
  })().catch((error) => { identityPromise = null; throw error; });
  await identityPromise;
}
export function resetIdentity() {
  memoryId = crypto.randomUUID(); memoryToken = ""; identityPromise = null;
  try { for (const key of ["speakez-user", "speakez-token", "speakez-feedback"]) localStorage.removeItem(key); } catch { /* Memory-only identity. */ }
}
export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  await ensureIdentity();
  const response = await fetch(path, { ...options, headers: { ...authHeaders(), ...options.headers } });
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof result?.detail === "string" ? result.detail : result?.detail?.message ?? `Request failed (${response.status}).`);
  return result as T;
}
export const createSession = (mode: PracticeMode, camera_enabled: boolean) => api<{ id: string }>("/sessions", {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode, camera_enabled }),
});
export type StoredAnswer = { id: string; session_id: string; created_at: string; origin: string; response: ScoreResponse };
export type StoredSession = { id: string; mode: PracticeMode; camera_enabled: boolean; answers: StoredAnswer[] };
export type Dashboard = { answers: StoredAnswer[]; sessions: number; practice_seconds: number; skill_ratings: Record<string, number>; skill_source: string };
export const feedbackUrl = (result: ScoreResponse) => `/feedback?session=${encodeURIComponent(result.session_id)}&answer=${encodeURIComponent(result.answer_id)}`;
