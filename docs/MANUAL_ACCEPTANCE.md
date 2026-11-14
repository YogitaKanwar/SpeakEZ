# Manual acceptance checklist

Status: **not performed by humans in this sprint**. Automated Chromium/Chrome tests use synthetic devices and fixtures. Record dated pass/fail and a brief UX note for each manual case; do not retain participant audio/video for UX testing.

| Browser/device case | Camera off | Camera on with real calibration | Result/notes |
| --- | --- | --- | --- |
| Chrome, quiet room, laptop microphone | Pending | Pending | |
| Chrome, controlled background noise, laptop microphone | Pending | Pending | |
| Chrome, headset microphone | Pending | Pending | |
| Edge, quiet room, laptop microphone | Pending | Pending | |
| Edge, controlled background noise, laptop microphone | Pending | Pending | |
| Edge, headset microphone | Pending | Pending | |
| Approved HTTPS laptop and phone | Pending | Pending where supported | |

For each case, run Home → Mode Select → Record → Playback → Submit → Feedback → Replay → Retry → Comparison → Dashboard → Refresh. Verify camera is off by default, calibration completes only on a visible real face/pose, consent can be revoked before/after recording, only audio plus numeric summaries are uploaded, and camera-off eye/posture fields are null. Listen to spoken questions and test voice/pause/replay controls. Check that marker seeking agrees with actual audio only when real inference is available; mark mock evidence simulated.

Test denied/missing microphone, denied camera, recording under one second, a short answer under five seconds, silence, upload failure/retry, ML unavailable, provider timeout, scanned/invalid PDF, resume retention opt-in and Delete my data. Use disposable test identities. Confirm another test identity's data survives deletion. Test rate-limit feedback without burdening a public service. Actual English/non-English behavior must be checked with A's pipeline; automatic language detection is not currently verified.

Ask 3–5 consenting people to try the 5-minute drill, with no recordings retained for UX research. Record anonymous participant labels, device/browser, completion, confusing step, permission wording feedback and suggested improvement. Do not invent participant responses or mark this gate complete until the trials occur.
