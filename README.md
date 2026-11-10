# SpeakEZ

SpeakEZ is an AI/ML communication-coaching capstone. B1 establishes a React/Vite frontend and FastAPI backend with a deterministic mock scorer. B3 adds real microphone recording, playback, and ephemeral audio ingestion. **Every score, transcript, explanation, and recommendation remains simulated; no trained ML models are loaded.**

Raw webcam video is not part of the API contract. When camera practice is enabled, only browser-computed aggregate metrics are represented. The B1 mock creates sample aggregate values and sends no video.

## Requirements

- Windows 10/11 with PowerShell
- Node.js 20 or newer and npm
- Python 3.11 or newer (`python` must resolve to that interpreter)

The project defaults to `ML_MODE=mock`, `DEVICE=cpu` and `COMPUTE_TYPE=int8`. No GPU, paid service, or real-model dependencies are installed. Real mode has a prepared callable adapter and explicit blockers documented below.

The backend reads `backend\.env` when present. Its checked-in example contains:

```text
ML_MODE=mock
DEVICE=cpu
```

## Start the backend

In a PowerShell window at the repository root:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item ..\.env.example .env
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

The API listens at `http://127.0.0.1:8000`. Interactive API documentation is at `http://127.0.0.1:8000/docs`.

Verify health in another PowerShell window:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

Expected health fields include `status: ok`, `ml_mode: mock`, `device: cpu`, and `model_load_time_ms: 0.0`. In mock mode no model is loaded, so the load duration is zero.

Try scoring with the camera off:

```powershell
$body = @{
    mode = "drill_5"
    webcam_enabled = $false
} | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8000/api/score -Method Post -ContentType "application/json" -Body $body
```

To try the camera-on variant, change `webcam_enabled` to `$true`. Supported `mode` values are `drill_5`, `focus_15`, and `full_30`.

## Start the frontend

In a second PowerShell window at the repository root:

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Open the Vite URL shown in the terminal (normally `http://localhost:5173`). The Vite development server proxies `/api` and `/health` to the backend on port 8000. Start the backend first. Use **Start Practice** to select a mode and consent to simulated camera aggregates for this session, or use the Home **5-minute Daily Drill** shortcut. Session provides both **Try a sample answer** and real audio recording.

Build the frontend for production with:

```powershell
cd frontend
npm.cmd run build
```

## Run backend tests

In a PowerShell window at the repository root:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest_cache/b3
```

Tests validate contract fields and ranges, timestamp bounds, pause and filler samples, camera-off nulls, camera-on metrics, all practice modes, and the health/scoring endpoints.

## B3 real audio recording

On HTTPS or localhost, select a mode and click **Start recording**, then grant microphone permission. The app requests audio only. A timer and live microphone level meter run while recording. Click **Stop recording**, use the audio player to listen or replay, then **Re-record** or **Submit recording**. Recording stops automatically at 180 seconds. Empty recordings, recordings shorter than one second, and files larger than 10 MiB are rejected. Upload failures retain local playback and allow retry. Reloading or closing the page discards the browser recording.

The browser uses native `getUserMedia` and `MediaRecorder`, preferring Opus WebM, then Ogg, then MP4. The level meter uses Web Audio and has no connection to speakers. Mode and webcam selection are captured when recording starts; re-record to change that recording's metadata. The webcam toggle still enables only B1 simulated aggregates and never requests a camera.

`POST /api/audio/score` accepts multipart fields:

- `audio`: WebM, Ogg, MP4, or WAV audio, at most 10 MiB and 1–180 decoded seconds.
- `metadata`: a JSON string matching the existing `ScoreRequest` schema (`session_id`, `answer_id`, `mode`, `question_text`, `target_skill`, `difficulty`, `webcam_enabled`). The UI creates a session UUID and a fresh answer UUID per recording.

The backend limits request bytes before multipart parsing (10 MiB plus 64 KiB for form overhead), checks MIME type and file size, and uses ffmpeg to decode to 16 kHz, mono, signed 16-bit PCM WAV. Duration is checked from the decoded WAV, independent of client metadata. Decoder execution has a 30-second timeout and a bounded output duration. Source and normalized files live in an isolated temporary directory and are deleted on both success and failure; recordings are never persisted by the app. Mock upload responses keep the unchanged B1 `ScoreResponse` shape and `simulated: true`, but use the actual decoded duration and an empty transcript/event list, with `audio_analysis_unavailable` and `scores_and_audio_features_simulated` flags. No canned transcript is assigned to a new recording. The score/feature numbers remain explicitly synthetic demo values. In mock mode, JSON `POST /api/score` continues returning the original B1 sample unchanged.

Conversion uses `FFMPEG_BINARY` when set, then a system `ffmpeg`, then the binary bundled by `imageio-ffmpeg` in `requirements.txt`. No separate Windows ffmpeg installation is required. Errors return 413 for size, 415 for unsupported MIME type, 422 for missing/invalid metadata, corrupt audio or duration violations, and 503 if conversion is unavailable. No audio or transcript is sent to an external model service.

## Browser tests

From `frontend/`, with backend dependencies and Google Chrome already installed (Chrome is used for the native permission-denial test):

```powershell
npm.cmd install
npx.cmd playwright install chromium
npm.cmd run test:e2e
```

Playwright starts both local servers; ports 8000 and 5173 must be free. Tests exercise native browser recording with Chromium's synthetic microphone device, a nonzero level meter, timer, stop, playback/replay, re-record, real multipart upload through ffmpeg, camera-off behavior, microphone denial, short recording rejection, upload retry, and the existing sample modes/webcam/chart. They also cover B2 navigation, browser history, camera-consent reset/revocation, responsive layouts at 375/768/1440 pixels, light/dark mode, empty states and tab-data clearing. The synthetic device verifies the recording pipeline without capturing room audio; physical microphone quality and other browsers require manual checks. Backend tests separately exercise real WAV/WebM/Ogg/MP4 conversion, normalized format, metadata, request/file limits, decoded duration, converter failures, temporary-file cleanup, UTF-16 fixture loading, strict ML handoff validation and the real-mode callable boundary.

## B2 shell and ML handoff

The seven routed pages are Home, Mode Select, Session, Feedback, Resume, Dashboard and Privacy. Camera consent is held in app memory only and resets on reload, session end and every newly started session. It can be revoked while recording, which also clears the pending upload's camera flag. Only the theme preference persists. Resume matching, database-backed dashboard trends and live camera inference are explicitly labelled as later work; B2 uses placeholders as specified by the playbook. See [B2 audit](docs/B2_AUDIT.md).

The UTF-16 handoff is a test fixture, never an inference model or upload fallback. The typed adapter preserves source values and reports validation issues rather than fixing them. See [sample findings](docs/sample_validation_report.json) and [Member A integration boundary and blockers](docs/ML_HANDOFF.md). `ML_MODE=real` accepts a configurable CPU/int8 processing function and calls it with normalized WAV audio, but cannot return fabricated missing scores. The frozen `simulated: true` literal also requires a coordinated provenance update before any real inference response can truthfully satisfy it. Missing modules and incomplete/incompatible output fail explicitly with 503; JSON-only scoring in real mode returns 409. The frozen response schema remains unchanged.

## B1 mock response notes

`POST /api/score` accepts optional session/answer metadata, the practice mode, and `webcam_enabled`. It returns a deterministic 32-second sample answer in the complete response contract, including the answer record, simulated speech events, audio features, webcam aggregates, scores, explanations, flags, and adaptive recommendations. `simulated: true` explicitly marks every response as mock output.

The sample numeric conventions are:

- Timestamps and durations: seconds from recording start; event end must be after start and within the sample duration.
- `wpm`: words per minute. `speech_ratio` and `pause_ratio`: fractions in `[0, 1]`; `avg_pause_sec`: seconds.
- `pitch_mean` and `pitch_std`: Hz. `energy_std`: normalized amplitude variability in `[0, 1]`.
- `jitter` and `shimmer`: dimensionless relative variation ratios, represented in `[0, 1]`.
- `filler_rate`: filler events per minute. `repetition_rate`: repeated content-word fraction in `[0, 1]`.
- `gaze_ratio` and `posture_score`: fractions in `[0, 1]`; `head_pose_var`: non-negative normalized variance; camera event timestamps are seconds.
- Scores and adaptive `skill_ratings`: `[0, 100]`. `next_difficulty`: integer in `[1, 5]`. The mock sets `eye_contact` and `posture` to `null` when the camera is off. `impact` is a simulated relative impact value in `[0, 1]`.

## Project layout

```text
frontend/  React, Vite, Tailwind CSS, and Recharts
backend/   FastAPI API, Pydantic contract models, deterministic mock, and pytest tests
ml/        Reserved for later ML work; no real models are included in B1
```
