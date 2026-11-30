# SpeakEZ

SpeakEZ is a communication-coaching capstone with a React/Vite frontend and FastAPI/SQLite backend. Member B workflows through B10 include real microphone recording, persistent feedback, browser-only MediaPipe camera estimates, optional LLM interviewing, resume preparation, replay, retry and progress views. **Speech scores remain simulated until Member A's actual scoring/fusion modules are integrated. Newly recorded audio receives no canned transcript. Camera estimates and local fallbacks are labelled separately.**

Current release evidence: [B1–B12 audit](docs/B1_B12_FINAL_AUDIT.md), [QA results](docs/FINAL_QA_REPORT.md), [ML status](docs/ML_INTEGRATION_STATUS.md), [release gates](docs/RELEASE_READINESS.md) and [deployment instructions](docs/DEPLOYMENT.md). The local simulated application is verified; real ML and public HTTPS acceptance remain blocked by external assets/runtime checks. Earlier stage notes describe historical checkpoints.

The final sprint adds production anonymous bearer tokens, server-side Delete my data, rate/body limits, bounded reusable processing, Docker/HTTPS definitions, and 20 audio plus 7 video synthetic QA fixtures. Current automated results are 222 backend + 3 shared-ML passes (2 inference skips), 36 development browser passes and 10 production-token smoke passes. Generated media, local databases, model weights and secrets are not committed.

Raw webcam video is never uploaded or recorded. Calibrated local Face/Pose Landmarker estimates are reduced to contract aggregates and timestamped events. A sample-button response is still explicitly simulated; it does not claim to measure the current webcam.

## Requirements

- Windows 10/11 with PowerShell
- Node.js 20 or newer and npm
- Python 3.11 or newer (`python` must resolve to that interpreter)

The project defaults to `ML_MODE=mock`, `DEVICE=cpu` and `COMPUTE_TYPE=int8`. No GPU, paid service, or real-model dependencies are installed. Real mode has a prepared callable adapter and explicit blockers documented below.

## Architecture and privacy boundary

The browser records audio only, runs MediaPipe locally and retains at most three recent replay clips in tab memory. A same-origin frontend proxy calls FastAPI; it validates and converts audio into temporary 16 kHz mono WAVs, calls a bounded ML/PDF worker when configured, saves contract feedback in SQLite and deletes temporary files. An optional server-only LLM sees text/numerical context, never video frames. Mock results remain explicitly simulated.

```mermaid
flowchart LR
  Browser -->|audio and numeric aggregates| Proxy[Frontend proxy]
  Browser -->|local frames only| MediaPipe
  Proxy --> API[FastAPI]
  API --> SQLite
  API --> Worker[Bounded reusable worker]
  Worker --> ML[Member A modules and separately supplied models]
  API -->|optional text only| LLM
```

Production requires `APP_ENV=production`, a private stable `APP_SECRET`, explicit HTTPS `CORS_ORIGINS` and issued anonymous identity tokens. A UUID alone is accepted only for local prototype compatibility. Delete my data removes the current identity's saved records and demo; backup/provider retention remains an operator responsibility. See the deployment runbook before exposing any service.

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

The development/build pre-scripts prepare the local MediaPipe WASM and pinned model assets automatically when missing. These downloads stay in ignored `frontend/public/vision/`; a fresh checkout needs network access for the first asset setup. They are landmark models, not Member A's trained communication/classifier models.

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

The browser uses native `getUserMedia` and `MediaRecorder`, preferring Opus WebM, then Ogg, then MP4. The level meter uses Web Audio and has no connection to speakers. The current question/skill/difficulty are captured with each recording. Camera consent is optional, memory-only, revocable during recording, and reset for a new session. Denial or unavailable calibration falls back to audio-only null webcam metrics. Session-mode changes create a matching new stored session and deadline. Recording length is bounded by remaining mode time and the 180-second upload cap.

`POST /api/audio/score` accepts multipart fields:

- `audio`: WebM, Ogg, MP4, or WAV audio, at most 10 MiB and 1–180 decoded seconds.
- `metadata`: a JSON string matching the existing `ScoreRequest` schema (`session_id`, `answer_id`, `mode`, `question_text`, `target_skill`, `difficulty`, `webcam_enabled`). The UI creates a session UUID and a fresh answer UUID per recording.

The backend limits request bytes before multipart parsing (10 MiB plus 64 KiB for form overhead), checks MIME type and file size, and uses ffmpeg to decode to 16 kHz, mono, signed 16-bit PCM WAV. Duration is checked from the decoded WAV, independent of client metadata. Decoder execution has a 30-second timeout and a bounded output duration. Source and normalized files live in an isolated temporary directory and are deleted on both success and failure; recordings are never persisted by the app. Mock upload responses keep `simulated: true` in the revised `ScoreResponse` contract, but use the actual decoded duration and an empty transcript/event list, with `audio_analysis_unavailable` and `scores_and_audio_features_simulated` flags. No canned transcript is assigned to a new recording. The score/feature numbers remain explicitly synthetic demo values. In mock mode, JSON `POST /api/score` continues returning the original B1 sample unchanged.

Conversion uses `FFMPEG_BINARY` when set, then a system `ffmpeg`, then the binary bundled by `imageio-ffmpeg` in `requirements.txt`. No separate Windows ffmpeg installation is required. Errors return 413 for size, 415 for unsupported MIME type, 422 for missing/invalid metadata, corrupt audio or duration violations, and 503 if conversion is unavailable. No audio is sent to an external model service. In real mode, a configured provider can receive question/transcript text through the shared relevance rubric and separate structure assessor; without a provider, the rubric is null and local fallback stays labelled.

## Browser tests

From `frontend/`, with backend dependencies and Google Chrome already installed (Chrome is used for the native permission-denial test):

```powershell
npm.cmd install
npx.cmd playwright install chromium
npm.cmd run test:e2e
```

Playwright starts both local servers; ports 8000 and 5173 must be free. Tests exercise native browser recording with Chromium's synthetic microphone device, a nonzero level meter, timer, stop, playback/replay, re-record, real multipart upload through ffmpeg, camera-off behavior, microphone denial, short recording rejection, upload retry, and the existing sample modes/webcam/chart. They also cover B2 navigation, browser history, camera-consent reset/revocation, responsive layouts at 375/768/1440 pixels, light/dark mode, empty states and tab-data clearing. The synthetic device verifies the recording pipeline without capturing room audio; physical microphone quality and other browsers require manual checks. Backend tests separately exercise real WAV/WebM/Ogg/MP4 conversion, normalized format, metadata, request/file limits, decoded duration, converter failures, temporary-file cleanup, UTF-16 fixture loading, strict ML handoff validation and the real-mode callable boundary.

## B2 shell and ML handoff

The seven routed pages are Home, Mode Select, Session, Feedback, Resume, Dashboard and Privacy; hidden `/capture` exports labelled numeric camera features. Camera consent resets on reload/session end/new session. Browser storage retains only the anonymous identity, theme and last-feedback pointer; no audio, camera frames or full resume are written there. SQLite stores feedback, ratings and explicitly consented full resumes. See [B4 storage](docs/B4_STORAGE.md), [B5 camera](docs/B5_CAMERA.md), [B6 interviewer](docs/B6_INTERVIEW.md), [B7 resume](docs/B7_RESUME.md), [B8 replay](docs/B8_FEEDBACK.md), [B9 coaching](docs/B9_COACHING.md) and [B10 Dashboard](docs/B10_DASHBOARD.md).

The UTF-16 handoff is a test fixture, never an inference model or upload fallback. The typed adapter preserves source values and reports validation issues rather than fixing them. See [sample findings](docs/sample_validation_report.json) and [Member A integration boundary and blockers](docs/ML_HANDOFF.md). `ML_MODE=real` accepts a configurable CPU/int8 processing function and calls it with normalized WAV audio, but cannot return fabricated missing scores. The coordinated Python/TypeScript contract now supports `simulated: false` for validated real output, nullable unavailable scores, and explicit Topic match versus rubric Relevance labels. Missing modules and incomplete/incompatible output fail explicitly with 503; JSON-only scoring in real mode returns 409. See [the current teammate handoff](docs/ML_INTEGRATION_REPLY.md) for the exact signature including the new `assess_answer` callback, output schema, ML-venv launch commands and camera capture script.

## Persistent APIs and fallbacks

| Endpoint | Purpose |
| --- | --- |
| `POST /sessions` | Anonymous owner-scoped session creation |
| `POST /answers` | Multipart audio plus question/session metadata, temporary conversion/deletion, transactional feedback storage |
| `GET /sessions/{id}` | Retrieve saved responses after refresh |
| `GET /dashboard` | Recording history, duration, source-separated ratings/trends and camera filters |
| `POST /next-drill` | Member A adaptive adapter or labelled weakest-skill fallback |
| `GET /answers/{id}/comparison` | Persisted linked retry comparison |
| `POST /demo/seed` | Separate owner-scoped, idempotent 12-session demonstration profile |
| `POST /interview/questions`, `/followup`, `/structure` | Validated optional LLM or local question/checklist fallback |
| `POST /resume/extract`, `/prepare` | Local PDF extraction, matcher adapter and grounded resume questions |
| `GET /health` | Mode/device and explicit inference readiness limitations |

The browser sends `X-User-ID` and its issued anonymous `X-User-Token` for persisted resources. Production requires a valid signed token; local development retains UUID compatibility for existing records. This is anonymous access, not a named account or recovery service. The default database is `backend/speakez.db`; startup creates missing tables without dropping data. `DATABASE_URL` can select another SQLite file. Demo scores and histories never modify normal drill ratings. Resume full-text storage and external LLM tailoring are separate opt-ins. The backend never retains raw audio for replay; at most three recent clips remain in tab memory and vanish on reload. Privacy/security implementation and deployment packaging are present; the remaining B11/B12 human/runtime/HTTPS acceptance gates are documented. No production service has been deployed.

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

## Run with Docker

From the repository root, run:

```powershell
docker compose up --build
```

Then open [http://localhost:3000](http://localhost:3000). Docker demo mode needs no `.env` file, API keys, or GPU. It runs the backend with `ML_MODE=mock`, so responses are explicitly labelled as simulated. SQLite data is stored in the named `speakez-data` volume.

The first build needs internet access to install the frontend packages and download the MediaPipe WASM and landmark model assets. Real-mode setup, including model weights, device configuration, and optional LLM credentials, is documented separately in [the deployment runbook](docs/DEPLOYMENT.md) and [the ML integration handoff](docs/ML_HANDOFF.md).

Stop the stack with `docker compose down`; this preserves the named data volume.
