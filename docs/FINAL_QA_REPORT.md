# Final QA report

Executed 2026-11-14 on Windows with backend Python 3.14.10, the recorded backend dependency snapshot, installed Node/npm, Chromium and Chrome. No physical recording, live LLM request, real-model inference, Docker runtime or public deployment is represented by these results.

## Results and accounting

| Check | Result | Scope |
| --- | --- | --- |
| Backend pytest | 222 passed, 2 skipped | Contract, persisted history, ownership, corruption handling, privacy, rate/input limits, spawned worker reuse/timeout, resume mapping and generated media |
| Available shared ML rubric tests | 3 passed | Actual shared rubric with controlled provider callbacks, not a live LLM |
| Combined backend + shared rubric command | 225 passed, 2 skipped | Skips are real adaptive selection (missing source) and synthetic ASR (missing dependencies/checkpoints) |
| Full development Playwright suite | 36 passed | All existing scenarios plus deletion and eight procedural-video cases |
| Production-token Playwright smoke | 10 passed | Recording/upload/retry, exact question preservation, deletion, permission denial, sample modes and resume flow; isolated processing enabled |
| Frontend production build | Passed | TypeScript and Vite; local MediaPipe assets prepared |
| Frontend lint | Passed | `tsc --noEmit` with strict/unused checks |
| Python lint | Passed | Ruff fatal-syntax/undefined-name/control-flow rules across backend, ML and tools |
| Dependency consistency | Passed | `pip check`; this is not a vulnerability audit |
| Repository secret/artifact scan | Passed | High-confidence key patterns, private keys, forbidden data/media/weights and large source candidates; not a guarantee that every secret format is detected |
| Question bank | Unchanged | 60 questions validated, supported existing skill names, integer levels 1–5, original SHA-256 retained |
| Compose configuration | YAML parsed and source reviewed | Docker engine/CLI absent, so image builds, Compose validation and container runtime are unverified |

Production browser checks used an ephemeral test-only signing secret, isolated `.pytest_cache/browser.sqlite`, synthetic microphone/camera devices and test-controlled responses. Request throttling was relaxed only for the browser suite; backend rate-limit tests independently assert 429 and Retry-After. No production data was deleted. Source `backend/speakez.db` is ignored and was not used by deletion tests.

## Commands

```powershell
backend/.venv/Scripts/python.exe -m pytest backend/tests ml/tests/test_rubric_relevance.py -q --tb=short
backend/.venv/Scripts/python.exe -m pytest backend/tests/test_synthetic_fixtures.py -q
backend/.venv/Scripts/python.exe -m ruff check backend ml tools
backend/.venv/Scripts/python.exe -m pip check
backend/.venv/Scripts/python.exe tools/check_repository.py
cd frontend
npm.cmd run lint
npm.cmd run build
npx.cmd playwright test
```

The additional production smoke sets `APP_ENV=production`, a test-only `APP_SECRET`, an explicit test HTTPS `CORS_ORIGINS`, and `RATE_LIMIT_PER_MINUTE=10000`, then runs coaching, privacy, recording, permissions and resume browser files. It verifies production authentication behavior over localhost; it is not HTTPS deployment evidence.

## ML collection failures are not passes

Attempting collection of the full `ml/tests` suite produced **8 collection errors**: adaptive source missing; API/config Torch import missing; NumPy missing for audio/calibration/relevance; spaCy missing for resume matching; Pandas missing for rubric tooling. Only the three separately executed dependency-light shared-rubric tests are counted as ML passes. Existing ML experiment CSVs and simulation plots are upstream artifacts, not independently reproduced results.

## Verified functional flow

Home/mode selection → native recording → playback → multipart upload → simulated feedback → private-tab replay/seek → same-question retry → saved comparison → dashboard and refresh all work in automated browser tests. Camera consent, permission denial, revocation and camera-off fields are checked. MediaPipe actually initializes from local assets. Generated MP4 playback/captureStream supplies only procedural test frames; numeric feature tests supply explicitly synthetic metrics. A real calibrated face/posture capture and physical device matrix remain unperformed.

All 20 generated WAVs were uploaded and normalized, their formats/hashes and known silence boundaries checked, and temporary output deletion verified. All seven generated MP4s were decoded with ffmpeg and played in the browser. Lexical and pause helpers operate on known construction inputs. Neither ASR accuracy nor actual human gaze/posture quality was measured.

## Regressions fixed during verification

The original browser assertions allowed only UUID/theme/feedback storage and three API calls. They now account for the anonymous bearer token and identity endpoint while still proving that camera consent is never persisted and video frames are not posted. A TypeScript inferred UUID-template type was corrected to a string for server-issued IDs. Ruff identified and fixed an undefined `Any` annotation in A's calibration tool. No training, Elo or scoring formulas changed.

One upstream Starlette/httpx deprecation warning remains. Node reports NO_COLOR/FORCE_COLOR warnings in test tooling. These are warnings, not failed checks. Physical Chrome/Edge testing, live provider verification, real ML execution, independent dataset evaluation, Docker execution, public HTTPS acceptance and the recorded demonstration remain outstanding; see [RELEASE_READINESS.md](RELEASE_READINESS.md).
