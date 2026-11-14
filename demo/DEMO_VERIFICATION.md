# SpeakEZ final demonstration verification

**Result: successfully recorded, encoded, decoded and played in Google Chrome.**

- Final file: `C:\Users\Admin\SpeakEZ\demo\SpeakEZ_Final_Demo.mp4`
- Duration: **03:54 (234.96 seconds)**; target 3–4 minutes satisfied.
- Size: 11,582,696 bytes (11.05 MiB).
- SHA-256: `8c8f9b989288a441d259de4ec3faa882aef9ca158bc50d3cf301c3f5315980b0`.
- Format: H.264 yuv420p 1920x1080 25fps; AAC 48kHz stereo; offline Zira narration + real captured synthetic-mic excerpt.
- Captured app source commit: `4d6b1700b1ad1725cd4ea43385b40863eb10f49b`.

## Capture authenticity and environment

The frontend and backend both started successfully from the existing repository. Backend health reported mock mode, CPU and explicit simulated provenance. Member A's adaptive source and the Torch/Whisper/Librosa inference environment remain absent. This video makes no real trained-inference claim. No application or model functionality was changed to make the recording.

Playwright records the actual locally running React application in installed Google Chrome. All interactions execute against FastAPI and a fresh disposable SQLite database. No API response is intercepted or replaced and no app screenshot is fabricated. The final video keeps the successful capture continuous at 1× speed, with branded framing and disclosure captions added around it. A preliminary automation rehearsal used an overly exact mode-button locator; its recorder selector was corrected and a fresh complete take was recorded. Failed rehearsal footage is not spliced into the final film.

Synthetic microphone: `test_fixtures/synthetic/audio/synthetic_01_clear.wav`; SHA-256 `915ce2417216732c8948c914a8f66bd804d1aa6fb80dba6e8a317964c3a5ee3a`. Chromium's fake-audio-file device supplies this existing offline TTS fixture to native MediaRecorder. It is not a human microphone performance. Offline Microsoft Zira TTS supplies narration, and a 3.5-second actual captured synthetic-microphone excerpt is mixed at the observed replay time. No cloud TTS/provider, private resume or human recording was used.

## Executed recording/upload checks

| Capture | Result | Decoded duration | Camera contract | Feedback provenance |
| --- | --- | --- | --- | --- |
| 1 | HTTP 200 | 13.140s | Camera off / all summary fields null | Simulated scores; no transcript/events invented |
| 2 | HTTP 200 | 9.120s | Camera off / all summary fields null | Simulated scores; no transcript/events invented |

Both uploads returned 200 from the real endpoint. Retry uses a new answer ID and preserves question text, target skill and difficulty. The comparison endpoint returned only zero score deltas, as expected from the deterministic mock. Browser replay advanced beyond three seconds and an actual seek reached six seconds. No runtime page errors or failed mutating API responses occurred in the successful take.

## Transcript/timeline limitation

Actual microphone recordings correctly have no transcript or speech events while real ASR is unavailable. The app's explicit 'Try a sample answer' control separately demonstrates simulated transcript highlighting, pause/timestamp markers and reasons. These are built-in example data, not evidence extracted from the synthetic microphone. Sample timeline buttons are disabled without the original sample audio. Therefore clickable speech-marker alignment to a measured answer is **not** claimed; ordinary replay and seeking of the captured clip are genuinely demonstrated.

## Media and playback verification

- FFmpeg decoded the entire final video/audio file with no decoding errors.
- Chrome's native HTMLVideoElement loaded 1920×1080 video, duration 234.960s, and reported no media error.
- Native playback advanced, decoded 973 frames during the check, and successfully sought/replayed recording, comparison, sample, dashboard and architecture chapters.
- Browser audio decoder reported 624102 decoded bytes; the final audio contains authorized TTS and the captured synthetic excerpt.
- Representative frames and disclosure captions were inspected visually. Chapter labels, simulated-data disclosures, feedback, comparison and dashboard remain readable.

## Delivered versus remaining

The requested 3–4-minute local screen-recorded demonstration is delivered. The video is excluded from Git; this report, script, shot list and reproduction scripts are committed. The original B12 public HTTPS acceptance gate, real-model integration, physical-device calibration and independent human evaluation remain separate outstanding work. No deployment or public publication was performed.

Human action for this artifact: optionally watch/listen to the final MP4 and approve any external sharing or upload. No further human action is required to create the recording itself. The demonstration-code commit SHA is provided in the final delivery message; the captured application revision is recorded above.
