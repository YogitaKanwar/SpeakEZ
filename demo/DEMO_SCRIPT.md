# SpeakEZ final demonstration script

Recorded from the actual local application on 2026-11-14. Final duration: **03:54 (234.96 seconds)**.

The screen capture is continuous and runs at normal speed. The framing, chapter titles and disclosure captions are video annotations, not app features. Narration uses the authorized offline Microsoft Zira Desktop TTS voice. Microphone input uses the existing Microsoft David synthetic speech fixture. A short replay excerpt comes from the actual browser-captured clip; no human performance is claimed.

## Narration and on-screen disclosures

### 01 — 00:00–00:14 — Practice with purpose

This is SpeakEZ, an interview practice application. This demonstration records the running interface. Microphone input is synthetic speech, and all displayed communication scores are explicitly simulated.

On-screen caption: ACTUAL SPEAKEZ APPLICATION  |  Mock scoring + synthetic microphone input

### 02 — 00:14–00:28 — Three ways to practise

Choose a five minute Daily Drill, a three question Focus session, or a six question Full Mock. Each mode has its own question plan and session timer.

On-screen caption: Daily Drill: 1 question / 5 min   •   Focus: 3 / 15 min   •   Full Mock: 6 / 30 min

### 03 — 00:28–00:38 — Camera consent is optional

Camera use is optional for each session. Video stays in the browser. For this recording, the camera remains off.

On-screen caption: Per-session consent only  |  This demonstration records with CAMERA OFF

### 04 — 00:38–00:48 — Start a Daily Drill

Daily Drill requests a targeted question from the backend. The missing adaptive module is handled by the application's labelled deterministic fallback.

On-screen caption: Real question selection request  |  Labelled deterministic fallback; Elo source is unavailable

### 05 — 00:49–01:06 — Record an answer

The native browser recorder now receives our existing synthetic speech fixture. The timer and level meter are live. We stop the recording and keep the captured audio for playback.

On-screen caption: Native MediaRecorder  |  Existing offline TTS fixture, NOT a human performance

### 06 — 01:06–01:19 — Submit and inspect feedback

Submission uses the real upload endpoint. FastAPI converts and validates the audio, stores the response, and returns simulated feedback. No transcript is invented for this recording.

On-screen caption: Actual multipart upload → FastAPI → SQLite  |  HTTP 200; scores remain simulated

### 07 — 01:19–01:34 — Replay the captured audio

The Feedback page can replay the actual captured clip. The following short excerpt is synthetic speech from the microphone fixture. Raw backend audio is not retained.

On-screen caption: Real browser playback  |  Synthetic voice; replay audio is temporary and tab-local

### 08 — 01:34–01:52 — Try the same question again

Retry creates a new answer while preserving the original question, target skill, and difficulty. We record and submit a second synthetic microphone answer through the same application flow.

On-screen caption: A second genuine capture and upload  |  Question, target skill and difficulty are preserved

### 09 — 01:52–02:05 — Before and after, honestly

The saved comparison shows before, after, and per skill deltas. Here the deterministic mock gives zero changes. The interface correctly states that this is not evidence of voice improvement.

On-screen caption: Actual saved comparison  |  Zero mock-score deltas do NOT establish improvement

### 10 — 02:05–02:23 — Illustrative transcript and timeline

The built in sample separately illustrates transcript highlighting, pause markers, and timestamped reasons. These are simulated example data. Without the original sample audio, its timeline buttons remain disabled.

On-screen caption: BUILT-IN MOCK SAMPLE  |  These words and timestamps do not describe the recorded microphone answer

### 11 — 02:23–02:37 — Focus: a three-question plan

Focus opens a three question plan. We navigate the questions in the actual interface. Spoken question controls are available alongside the text, including pause and replay.

On-screen caption: Actual Focus session  |  Navigate questions and use the visible speech controls

### 12 — 02:37–02:51 — Full Mock with a follow-up

Full Mock starts with six questions. Asking a follow up adds a question to the plan. With no provider configured, this demonstration uses the labelled local fallback.

On-screen caption: Actual six-question session  |  A local fallback follow-up is added, not a live LLM response

### 13 — 02:51–03:09 — History, trends and next practice

The dashboard reloads saved answers and practice time. Its separate twelve session demonstration profile makes charts and camera filtering visible. Those trends are synthetic and never alter the user's own history.

On-screen caption: Real saved history + separate 12-session SYNTHETIC demo profile  |  No measured progress claim

### 14 — 03:09–03:21 — Privacy and retention

Privacy explains which data stays local, what feedback is saved, and how to delete an anonymous user's records. Camera summary metrics are separate from raw video.

On-screen caption: Local video processing • Temporary audio • Owner-scoped saved feedback • Delete my data

### 15 — 03:21–03:40 — Architecture and current limits

React and local MediaPipe run in the browser. FastAPI validates uploads and calls bounded processing workers, while SQLite stores feedback. Real models, adaptive source, and independent human evaluation remain external dependencies. Public HTTPS deployment is still pending.

On-screen caption: Browser + local MediaPipe → FastAPI + bounded processing → SQLite  |  Optional server-only LLM

### 16 — 03:41–03:54 — A working, clearly labelled practice loop

SpeakEZ's application loop is working and visibly labelled. This recording demonstrates actual interactions, with synthetic input and honest limitations, rather than claiming unavailable trained model results.

On-screen caption: Record → Review → Replay → Retry → Track  |  Screen capture and TTS narration; no human accuracy claim

## Reproduce

Run from the repository root with the existing backend environment, frontend packages, Google Chrome, Windows System.Speech voices and the generated synthetic microphone fixture:

```powershell
backend/.venv/Scripts/python.exe demo/prepare_demo.py
node demo/record_demo.mjs
backend/.venv/Scripts/python.exe demo/render_demo.py
node demo/verify_demo.mjs
backend/.venv/Scripts/python.exe demo/write_demo_reports.py
```

The recorder refuses to take over occupied ports 8000/5173, starts hidden isolated local servers, uses a fresh disposable SQLite file and browser identity, disables external LLM calls, captures real UI interactions, then stops only the processes it started. Timing is based on actual capture events, with room for the narration. A failed capture cannot be rendered as a successful final film. The MP4 and all disposable evidence/media are ignored by Git.
