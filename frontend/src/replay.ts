// Ephemeral browser replay only: never localStorage, IndexedDB or backend audio storage.
const recordings = new Map<string, string>();
export function rememberRecording(answerId: string, blob: Blob) {
  const previous = recordings.get(answerId);
  if (previous) URL.revokeObjectURL(previous);
  recordings.set(answerId, URL.createObjectURL(blob));
  while (recordings.size > 3) {
    const oldest = recordings.keys().next().value as string;
    URL.revokeObjectURL(recordings.get(oldest)!); recordings.delete(oldest);
  }
}
export const recordingUrl = (answerId: string) => recordings.get(answerId);
export function clearRecordings() { recordings.forEach((url) => URL.revokeObjectURL(url)); recordings.clear(); }
