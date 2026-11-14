# SpeakEZ final demonstration shot list

Actual source application revision: `4d6b1700b1ad1725cd4ea43385b40863eb10f49b`. Browser capture: 1600×900; final framed MP4: 1920×1080. Total: 234.96 seconds.

| Time | Actual screen/action | Visible disclosure |
| --- | --- | --- |
| 00:00–00:14 | Practice with purpose (`/`) | ACTUAL SPEAKEZ APPLICATION  /  Mock scoring + synthetic microphone input |
| 00:14–00:28 | Three ways to practise (`/modes`) | Daily Drill: 1 question / 5 min   •   Focus: 3 / 15 min   •   Full Mock: 6 / 30 min |
| 00:28–00:38 | Camera consent is optional (`/modes`) | Per-session consent only  /  This demonstration records with CAMERA OFF |
| 00:38–00:48 | Start a Daily Drill (`/session`) | Real question selection request  /  Labelled deterministic fallback; Elo source is unavailable |
| 00:49–01:06 | Record an answer (`/session`) | Native MediaRecorder  /  Existing offline TTS fixture, NOT a human performance |
| 01:06–01:19 | Submit and inspect feedback (`/session`) | Actual multipart upload → FastAPI → SQLite  /  HTTP 200; scores remain simulated |
| 01:19–01:34 | Replay the captured audio (`/feedback`) | Real browser playback  /  Synthetic voice; replay audio is temporary and tab-local |
| 01:34–01:52 | Try the same question again (`/session`) | A second genuine capture and upload  /  Question, target skill and difficulty are preserved |
| 01:52–02:05 | Before and after, honestly (`/session`) | Actual saved comparison  /  Zero mock-score deltas do NOT establish improvement |
| 02:05–02:23 | Illustrative transcript and timeline (`/session`) | BUILT-IN MOCK SAMPLE  /  These words and timestamps do not describe the recorded microphone answer |
| 02:23–02:37 | Focus: a three-question plan (`/session`) | Actual Focus session  /  Navigate questions and use the visible speech controls |
| 02:37–02:51 | Full Mock with a follow-up (`/session`) | Actual six-question session  /  A local fallback follow-up is added, not a live LLM response |
| 02:51–03:09 | History, trends and next practice (`/dashboard`) | Real saved history + separate 12-session SYNTHETIC demo profile  /  No measured progress claim |
| 03:09–03:21 | Privacy and retention (`/privacy`) | Local video processing • Temporary audio • Owner-scoped saved feedback • Delete my data |
| 03:21–03:40 | Architecture and current limits (`/privacy`) | Browser + local MediaPipe → FastAPI + bounded processing → SQLite  /  Optional server-only LLM |
| 03:41–03:54 | A working, clearly labelled practice loop (`/`) | Record → Review → Replay → Retry → Track  /  Screen capture and TTS narration; no human accuracy claim |

## Specific visible actions

- Mode cards are selected; camera consent is checked and then unchecked before the Daily Drill. No calibrated physical camera session is claimed.
- Two native MediaRecorder captures are submitted to the real `/answers` endpoint. The first clip is replayed and sought to six seconds; retry preserves question/skill/difficulty.
- The actual comparison shows zero deterministic mock deltas. It does not establish improvement.
- The application's built-in sample illustrates transcript highlights and timestamp markers. The sample's markers remain disabled because its original audio is not present; it is not substituted for the recorded answer.
- Focus navigates a three-question plan; Full Mock starts at six and adds an actual local fallback follow-up, producing seven questions.
- Dashboard first shows the two saved microphone answers, then its separate 12-session synthetic profile and camera-off filtering to six results.
- Privacy and closing narration explain the browser/FastAPI/SQLite architecture and missing real-model/public-deployment evidence. There is no fabricated architecture screen.
