# Member A integration handoff

This is the current Member B contract and supersedes the old B1 provenance freeze in historical checkpoint notes. Member A's `ml/a5-a9` feature work is now merged through origin/main commit `eea972f`, including the shared rubric, relevance scorer and resume matcher. The top-level `ml/api.py` adapter is still missing. Tests use an explicitly synthetic Python processor and HTTP transport, not Member A's trained models. No LLM key, endpoint, or model is configured locally; no live provider has been called.

Verification after merging Member A's features: **107 tests passed (104 backend tests plus 3 shared-rubric tests)**, production frontend build passed, and **5 targeted browser tests passed using installed Google Chrome** (retry, Topic match/Relevance labels, nullable scores, MediaPipe initialization/revocation and numeric CSV export). The bundled Playwright headless executable could not launch; a temporary Chrome-channel override was used and removed afterward. Camera tests used synthetic devices/features, not human capture data. One upstream Starlette/httpx deprecation warning remains in backend tests.

## 1. Entry point and exact signature

`backend/ml_service.py:process_recording` lazily loads `ML_PROCESSOR`, defaulting to `ml.api:process_audio` (file `ml/api.py`). Implement this synchronous callable:

```python
from typing import Callable

def process_audio(
    audio_path: str,
    *,
    device: str,
    compute_type: str,
    metadata: dict,
    assess_answer: Callable[[str], dict],
) -> dict:
    ...
```

`assess_answer` is a **new required keyword in this revised integration seam**. Please include it when implementing `ml/api.py`; the older proposed signature had only device, compute_type and metadata. The backend does not invoke old signatures as a fallback. Load/cache your models once, rather than once per answer. Configure `DEVICE=cuda` and `COMPUTE_TYPE=float16` for your GPU if supported by your processor; the backend passes those strings through. Defaults remain cpu/int8.

## 2. Input and rubric bridge

**Required correction from Member A:** B's live LLM relevance assessment must use the shared rubric in `ml/features/rubric_relevance.py`:

```python
from ml.features.rubric_relevance import rubric_relevance

result = rubric_relevance(question, answer, llm=her_wrapper)
```

Do not write a separate relevance prompt. The wrapper supplies LLM transport; the shared module owns the rubric. When the LLM is offline, `relevance_score` returns the similarity score labelled `topic_match`. Preserve that basis in the API/UI. The independent relevance prompt has been removed. `backend/relevance_rubric.py` now lazily imports the shared function and supplies `rubric_llm(prompt, *, temperature=0.0)`, matching the shared module contract. The shared result is `{score, reason}`. The shared feature module is now present after merging the latest main. Missing modules/provider or invalid output still leave the rubric null; no replacement rubric is generated.

`audio_path` is a string path to an existing **16 kHz, mono, signed 16-bit PCM WAV**, not bytes. It remains valid throughout this synchronous call, then the backend deletes both original and normalized audio, including on failure. Do not return the path for later/background processing.

`metadata` is `ScoreRequest.model_dump()`:

```python
{
    "session_id": str, "answer_id": str,
    "mode": "drill_5" | "focus_15" | "full_30",
    "question_text": str, "target_skill": str, "difficulty": int,  # 1..5
    "webcam_enabled": bool,
    "webcam_metrics": dict | None,
    "retry_of": str | None,
}
```

When present, webcam_metrics contains enabled, gaze_ratio, head_pose_var, posture_score, away_events, slouch_events. Ratios are 0..1, variance is nonnegative, and events use seconds relative to the recording. No video/frames are supplied. Camera-off metrics and camera scores must be null. Camera-enabled aggregates may be absent in direct API requests; the browser supplies calibrated aggregates when available. Do not invent missing camera measurements; reject unsupported camera-on input explicitly.

Your processor owns ASR. After obtaining the final transcript, use this bridge **inside process_audio**, before your relevance/fusion step:

```python
feedback = assess_answer(transcript)
rubric_score = feedback["relevance_rubric_score"]  # float 0..100, or None
relevance_result = relevance_score(
    metadata["question_text"], transcript, rubric_score=rubric_score
)
score = relevance_result["relevance_score"]  # Copy into scores.relevance.
# Preserve the scorer's declared semantics:
relevance_basis = "rubric" if relevance_result["score_type"] == "relevance" else "topic_match"
```

The callback returns source, prep, star, score (structure assessment), reasons, relevance_rubric_score and relevance_rubric_reason (one line). Its relevance fields must come from the shared `rubric_relevance` function above, through the backend transport wrapper. PREP/STAR assessment remains separate unless the shared rubric explicitly supports combining it. Offline/invalid relevance must leave the rubric null so `relevance_score` can return its `topic_match` fallback. Empty transcript gives unavailable feedback. Repeated callback access for the same transcript is cached within this answer; a different transcript is rejected. Return that same final transcript in speech.transcript. No audio or camera data is sent to the LLM.

The backend attaches the callback result as `content_feedback`; do not manufacture or return your own content_feedback. The feedback page reuses it without another LLM request. `/interview/structure` also supports question_text plus allow_llm; standalone calls default to local-only.

**Remaining integration:** implement the actual `ml/api.py` entry point around the now-merged Member A feature modules. The backend now calls `rubric_relevance(question, answer, llm=rubric_llm)` and maps score/reason into relevance_rubric_score/relevance_rubric_reason. Tests cover shared-function delegation, temperature zero, invalid/offline/missing-module fallback, the processor callback, and the actual shared rubric using a mocked provider. Full trained/GPU scoring is still unverified.

## 3. Exact output and ownership

Return **AudioPipelineOutput**, not full ScoreResponse. The exact generated schema is [ml_pipeline_output.schema.json](ml_pipeline_output.schema.json); authoritative Python models are in `backend/ml_adapter.py` and `backend/schemas.py`. Unknown pipeline fields are rejected.

| Pipeline field | What to return |
| --- | --- |
| speech | transcript, words [{word,start,end}], filler_events [{word,start,end}], pause_events [{start,end}] |
| audio_features | wpm, speech_ratio, pause_ratio, avg_pause_sec, pitch_mean, pitch_std, energy_std, jitter, shimmer, filler_rate, repetition_rate |
| scores | Explicit fluency, prosody, disfluency, relevance, structure, delivery_overall, each 0..100 **or null when unavailable**. Optional eye_contact, posture, vocal_assertiveness, vocal_energy default null. |
| webcam | enabled, gaze_ratio, head_pose_var, posture_score, away_events, slouch_events; all metrics/events null when off. Preserve the supplied aggregates and consent if using browser estimates. |
| explanations | List of {feature, direction: up/down, impact: 0..1, text, timestamp: seconds or null}; [] if unavailable. Do not invent impact values. |
| adaptive | {skill_ratings: {skill: rating 0..100}, next_skill, next_difficulty: 1..5, next_question_type}. Empty skill_ratings is allowed; select a clearly labelled local next practice if learned adaptation is unavailable. |
| flags | List of short status/provenance strings; use e.g. unavailable_structure, unavailable_fusion, webcam_browser_estimates, adaptive_fallback as applicable. |
| simulated | Explicitly false for actual inference; true/missing is rejected in real mode. |
| relevance_basis | topic_match (default) without a rubric, rubric only when the callback supplied a valid rubric and relevance_score actually used it. |
| duration_sec | Optional decoded duration in seconds. If provided, must agree with backend duration within 0.1 seconds. |

The backend keeps the answer record (IDs, mode, question, skill, difficulty), uses its decoded duration, flattens speech, validates all fields/timestamps, adds validation warning flags, attaches content_feedback, persists the answer and skill history, and builds retry comparisons/dashboard. Your code provides the actual feature/score/explanation/adaptive values; the backend does not synthesize missing numeric scores. The callback's structure score is an LLM assessment, not a trained model score: document/flag it if used in scores.structure or fusion.

Audio units: WPM is words/minute; filler_rate is fillers/minute; repetition_rate is a **fraction 0..1**, not repetitions/minute. Pitch values are Hz. speech_ratio, pause_ratio, energy_std, jitter and shimmer are fractions in 0..1. Event times are seconds with 0 <= start < end <= decoded duration, ordered and non-overlapping within each list. Pause events must be strictly longer than 0.7 seconds and must not overlap words. Transcript tokens must agree with timed words. Correct ASR/VAD alignment upstream; the adapter never rewrites measurements.

For browser camera estimates, eye_contact = 100*gaze_ratio and posture = 100*posture_score are labelled proxies with webcam_browser_estimates; they are not trained camera scores. Camera-on response validation still requires these scores. If your camera/fusion implementation is unavailable, begin the demo with the camera off. Missing required objects, invalid fields or processor errors produce 503; no mock output is substituted. JSON-only /api/score returns 409 in real mode.

## 4. Real provenance and UI changes

ScoreResponse.simulated is now a boolean in both Python and TypeScript. Mock paths remain true; validated real paths require false. Missing score numbers can be null and display Unavailable. This is a coordinated response revision: additive relevance_basis and content_feedback fields were added. Older saved responses default to topic_match, with no content_feedback.

The UI labels a score **Topic match** unless relevance_basis is rubric with validated callback feedback. Trends separate Topic match and Relevance; retry comparisons omit relevance deltas across different bases. Models working offline remain useful without an API key.

## 5. Skill state and next_drill

The backend owns persistence. The separate configurable `ADAPTIVE_PROCESSOR=ml.api:next_drill` receives:

```python
def next_drill(user_state: dict, mode: str) -> dict:
    # user_state = {"skill_ratings": {skill_name: float},
    #               "score_source": "measured" | "simulated"}
    return {"next_skill": ..., "difficulty": ..., "question_text": ..., "reason": ...}
```

difficulty is 1..5; next_skill/reason must be nonempty, question_text 5..1500 characters. No user ID or raw audio is passed. Do not keep user state in module globals. skill_ratings can be empty for a new user. The endpoint automatically prefers measured ratings if present, otherwise simulated history, and supports explicit source selection. Demo history is separate. In measured history, an adaptive relevance rating without rubric basis is stored as topic_match to keep the measures separate; rubric-backed ratings use relevance. Other skill keys are preserved.

If your callable is absent/invalid, the backend chooses a labelled weakest-skill practice from its local bank. Updating ratings occurs from process_audio's adaptive.skill_ratings after saving; next_drill is a read-only selection step. The audio callable does not currently receive historical user_state. If your rating update needs prior ratings rather than absolute ratings, we need an additional explicit contract change.

## 6. Python environment and requirements

The existing local `backend/.venv` is **Python 3.14.10**. The project/ML README recommends **3.11**; use your already working ML venv on your laptop. No additional backend package was introduced in this change. The backend uses httpx for the LLM rather than a provider SDK.

Local verification: all backend requirements already satisfied; `pip install --dry-run --no-index -r backend/requirements.txt` succeeded and `pip check` reported no broken requirements. **This is not a clean install or a compatibility check against your ML venv**: ml/.venv and GPU dependencies are absent here.

From the repository root on your laptop, with your ML environment already working:

```powershell
ml\.venv\Scripts\python.exe -m pip install --dry-run -r backend\requirements.txt
ml\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
ml\.venv\Scripts\python.exe -m pip check
ml\.venv\Scripts\python.exe -m pytest backend\tests -q --basetemp=.pytest_cache\ml-demo
ml\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Put ML_MODE=real, DEVICE=cuda, COMPUTE_TYPE=float16 and ML_PROCESSOR=ml.api:process_audio in backend/.env for your GPU, subject to your model's supported settings. Add all three LLM settings there only if enabling a provider; do not commit secrets. Launch without --reload for the demo to avoid repeated model initialization. Keep the frontend as a separate npm process; there is no requirement for a separately activated backend venv.

## 7. Time budget

Your **5-8 seconds on a warm GPU is acceptable**. Proposed demo target: model scoring around 10 seconds or less, total answer response under 30 seconds when practical, with margin below the frontend's **60-second upload timeout**. This is a target, not a GPU benchmark performed here. Prewarm/cache models before the demo and measure cold starts separately.

Current limits: 1-180-second recordings, 10 MiB upload, decoder subprocess timeout 30 seconds. LLM uses a 3-second connect timeout and 10-second read/write/pool timeouts, at most two attempts; this is not a hard overall wall-clock deadline. There is no separate inference worker deadline/cancellation. A client abort can occur while synchronous inference continues. Cache the shared rubric result within each answer and account separately for any PREP/STAR call; do not replace the shared rubric to reduce request count.

## Camera capture handoff

Human recordings are still pending; no synthetic CSVs are being represented as real subjects. Each person should collect **14 CSVs: seven behaviours x two lighting conditions**, 25 seconds each. The minimum capture time is 5 minutes 50 seconds plus calibration and transitions.

1. Start frontend/backend normally and open http://localhost:5173/capture.
2. Set Bright / even lighting. Consent to local processing, keep your face/shoulders visible, look at the lens and sit upright for calibration. Keep laptop position/distance fixed.
3. Select each label, click Capture 25 seconds, perform the script below, then download the CSV before the next capture.
4. Switch to Dim lighting, disable/re-enable the camera to recalibrate in neutral posture, then repeat all seven labels.
5. Filenames include lighting and behaviour; prefix them with an anonymous participant code (p1 or p2) before sharing by your agreed channel. CSV columns remain time_sec, numeric features, label; lighting is encoded in the filename. Do not mix both lighting conditions under the same filename.

| Label | Script for the 25 seconds |
| --- | --- |
| look_camera | Look at the lens with natural blinking; hold a neutral, upright pose. |
| look_down | Keep head mostly neutral and look down toward notes/keyboard. |
| look_side | Keep head mostly neutral and look away sideways. |
| head_turned | Turn the head sideways and hold comfortably; avoid leaving the camera frame. |
| upright | Sit upright with shoulders level. |
| slouch | Deliberately slump forward while remaining visible. |
| glances | Alternate about 3 seconds at the lens and 2 seconds away throughout. |

Raw video stays in the browser and is never recorded/uploaded; exported CSVs contain numeric training features. Avoid capturing other people in frame. Sending the actual CSVs requires the user's explicit recipient/channel instruction; no teammate message has been sent by this change.

## GitHub publication

During publication, origin/main advanced first to 595f93d (Member A fluency/prosody training scripts), then eea972f (the merged ml/a5-a9 feature branch). Both updates are preserved by a normal merge. The backend/shared-rubric wrapper was verified against the actual merged function using a mocked provider. Neither API keys nor local databases, recordings, model weights or environments are included.
