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

## Current callable boundary

The current signature, exact output ownership, nullable scores, real provenance,
combined LLM relevance/structure callback, skill state, GPU demo launch commands,
and camera script are documented in [ML_INTEGRATION_REPLY.md](ML_INTEGRATION_REPLY.md).
The generated pipeline schema is [ml_pipeline_output.schema.json](ml_pipeline_output.schema.json).

The older B1 freeze has been revised together in Python and TypeScript:
`simulated` is now boolean, real processing requires explicit false, absent scores
may be null, and relevance_basis/content_feedback carry the content provenance.
The strict timestamp/feature validation and no fabricated inference fallback remain.
Actual Member A inference still requires the unprovided ml/api.py and its models.
