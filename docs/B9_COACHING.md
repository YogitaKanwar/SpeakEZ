# Adaptive drill and retry integration

Daily Drill calls `/next-drill`, which reads source-separated persisted skill ratings. `ADAPTIVE_PROCESSOR=ml.api:next_drill` is a typed `(user_state, mode)` seam. Valid Member A decisions are used when present; missing/invalid code uses deterministic minimum-rating selection with stable tie-breaking and a matching local-bank question. No new performance score is invented by this fallback. Existing simulated ratings are labelled as such.

Retry preserves question text, target skill and difficulty, creates a new answer ID, and stores an ownership-checked link to the original. The backend rejects mismatched question/skill/difficulty. Before/After feedback reloads the link and computes arithmetic deltas from persisted scores. Fixed mock scores honestly give zero deltas; they are not evidence of an actual performance improvement. An optional LLM tip sees numerical deltas/provenance only; the local tip remains fully functional without credentials.

Question changes are disabled during recording/upload and while an unsubmitted recording is ready. Session countdowns use a stable deadline across route changes in the same active session. The recorder's maximum duration is bounded by remaining mode time as well as the existing 180-second upload cap. A new retry gets a new session deadline. Data-driven changes in simulated test skill histories verify different weakest-skill choices; real changes from human performances remain blocked by missing Member A scoring/fusion/adaptation code.

The incoming teammate multi-word filler event shape is now accepted when its text and outer timestamps exactly span contiguous words. Repetition units are still checked, not silently rescaled.
