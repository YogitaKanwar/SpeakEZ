# Audio handoff and real-mode blockers

`backend/tests/fixtures/sample_audio_output.utf16.json` is a byte-for-byte copy of the user-supplied `sample_audio_output.json` from Downloads, including its UTF-16 LE BOM. There was no `(1)`-suffixed JSON at that path. It is a test fixture, never an executable model, never selected for a newly uploaded recording, and never used as a fallback for a missing real processor.

`ml_adapter.py` provides typed Pydantic input models, an `AdapterReport` containing unchanged typed source values and diagnostics, and an optional full `ScoreResponse`. Nested `speech.transcript`, `words`, `filler_events`, `pause_events` flatten to the existing response fields; `audio_features` keeps its frozen names/units. Full fixture mapping requires independently available duration, scores, webcam state, explanations and adaptive data. Missing values are reported as unavailable, never filled with fabricated model scores. A complete explicitly labelled fixture can map into the frozen response for tests. Partial or invalid outputs cannot.

The loader supports UTF-16 LE with/without BOM, UTF-16 BOM detection and UTF-8. It reads JSON only. Validation rejects malformed/missing/unknown fields, invalid feature ranges/non-finite values, zero/reversed timestamps, unsorted/overlapping events, out-of-bounds events, pauses of 0.7 seconds or less, pause/word overlaps, transcript/word mismatches and unaligned filler events. Ambiguous contextual fillers and adjacent repetitions with zero reported repetition are warnings for upstream review, not automatic rewrites. WPM/filler counts, pause averages, ratio coverage and unusually low pitch are checked against available evidence; no underlying recording duration is guessed from timestamps or rates.

Run the sample inspection from the repository root:

```powershell
backend/.venv/Scripts/python.exe backend/inspect_sample.py backend/tests/fixtures/sample_audio_output.utf16.json --out docs/sample_validation_report.json
```

The report retains 20 issues from the supplied sample: 15 errors and 5 warnings. In particular:

- Three zero-duration words at 4.14, 30.42 and 39.90 seconds violate the frozen positive-duration contract.
- Two supplied pauses are exactly 0.7 seconds; the contract requires longer than 0.7 seconds.
- Five pauses overlap word intervals. Confirm the VAD/ASR alignment and time origin; do not move words or pauses without source audio evidence.
- `I am I am` appears while `repetition_rate=0.0`. The stated content-word fraction might exclude pronouns/auxiliaries, so Member A must define the denominator/token filtering and confirm whether this is intentional.
- `actually` at 59.58–60.00 is marked as a filler. It can carry meaning in “I am actually looking for an internship”; retain it and review context/audio.
- `pitch_mean=50.9214485497` Hz is low enough to review voiced filtering, octave errors and units. It is not automatically invalid and was not changed.
- Speech/pause ratios total about 0.84733, leaving about 15.27% unclassified. Confirm whether other time categories are intentional.
- Duration, scores, webcam, explanations and adaptive output are absent. The last word at 61.78 seconds does not establish the recording duration. `avg_pause_sec` agrees with the listed pauses; other supplied numbers are within declared numeric ranges. WPM and filler-rate consistency cannot be established without actual duration.

## Proposed callable boundary

`ML_MODE=mock` remains the default. `ML_MODE=real` is accepted without loading GPU packages. Set:

```text
ML_MODE=real
DEVICE=cpu
COMPUTE_TYPE=int8
ML_PROCESSOR=ml.api:process_audio
```

This callable name/signature is a proposed integration seam, not a claim about Member A's unprovided implementation. Set `ML_PROCESSOR` to the confirmed actual module and export name when available. The loader imports the configured callable lazily and caches it. Member A should load/cache model weights once within their module. The synchronous callable receives:

```python
def process_audio(audio_path: str, *, device: str, compute_type: str, metadata: dict) -> dict:
    # Implement with Member A's actual CPU-capable processor; no sample fallback.
    ...
```

`audio_path` points to an existing 16 kHz mono PCM WAV. Session/question metadata uses `ScoreRequest`. Return data matching `AudioPipelineOutput`; do not return an unrelated canned fixture. The adapter calls this while the temporary directory is alive, validates the result using decoded duration, then deletes source and normalized files on success or exceptions. Missing module/callable/dependencies, signature errors and invalid/incomplete output produce 503; JSON-only `/api/score` produces 409 in real mode because no recording was supplied. The frontend retains the local recording for retry and shows the server's message. No mock response is substituted in real mode. `/health` reports the requested mode; real model-load time stays `null` because no verified model loader/timing handoff exists.

## Required before real responses can succeed

1. Member A must deliver the actual processing function, confirmed signature, CPU/int8 dependencies/weights and output semantics, with corrected timestamp alignment or explanations for questionable measurements.
2. The audio-only sample lacks the required scoring, explanations and adaptive modules. Define which missing optional fields can be null; required frozen numeric fields cannot truthfully represent “unavailable”.
3. The frozen `ScoreResponse.simulated` is `Literal[True]`. Returning real inference as `true` would misrepresent provenance; silently changing this to a boolean would break the freeze. A coordinated schema/frontend change to support real provenance is needed. Until then the real adapter deliberately fails closed with `frozen_provenance_blocker`, even for otherwise complete processing output. This is tested; the frozen schema was not changed.

The current real-mode path is prepared and tested through the actual callable boundary using a test-only Python processor, but it is not claimed as working real ML inference. No new model training, external ML API, resume matcher or LLM integration was started.
