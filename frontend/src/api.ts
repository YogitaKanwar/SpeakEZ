import type { PracticeMode, ScoreResponse } from "./types";

let memoryId = crypto.randomUUID();
export function userId(): string {
  try {
    const saved = localStorage.getItem("speakez-user");
    if (saved) return saved;
    localStorage.setItem("speakez-user", memoryId);
  } catch { /* Tab-only identity when browser storage is blocked. */ }
  return memoryId;
}
export function authHeaders(): Record<string, string> { return { "X-User-ID": userId() }; }
export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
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
