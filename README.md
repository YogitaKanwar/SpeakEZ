# SpeakEZ

SpeakEZ is an AI/ML communication-coaching capstone. B1 establishes a React/Vite frontend and FastAPI backend with a deterministic mock scorer. **Every B1 score and explanation is simulated; no trained ML models are loaded.**

Raw webcam video is not part of the API contract. When camera practice is enabled, only browser-computed aggregate metrics are represented. The B1 mock creates sample aggregate values and sends no video.

## Requirements

- Windows 10/11 with PowerShell
- Node.js 20 or newer and npm
- Python 3.11 or newer

The project defaults to `ML_MODE=mock` and `DEVICE=cpu`. B1 adds no GPU, paid, or real-model dependencies.

The backend reads `backend\.env` when present. Its checked-in example contains:

```text
ML_MODE=mock
DEVICE=cpu
```

## Start the backend

In a PowerShell window at the repository root:

```powershell
cd backend
py -3.11 -m venv .venv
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

Open the Vite URL shown in the terminal (normally `http://localhost:5173`). The Vite development server proxies `/api` and `/health` to the backend on port 8000. Start the backend first, then select a practice mode, optionally enable simulated webcam aggregates, and click **Try a sample answer**.

Build the frontend for production with:

```powershell
cd frontend
npm.cmd run build
```

## Run backend tests

In a PowerShell window at the repository root:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

Tests validate contract fields and ranges, timestamp bounds, pause and filler samples, camera-off nulls, camera-on metrics, all practice modes, and the health/scoring endpoints.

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
