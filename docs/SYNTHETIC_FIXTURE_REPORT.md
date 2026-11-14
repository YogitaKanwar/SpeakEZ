# Synthetic fixture report

Generated and exercised locally on 2026-11-14. These assets are synthetic QA inputs, never human-performance labels or training data.

| Type | Count | Format | Actual range/size | Source |
| --- | --- | --- | --- | --- |
| Audio | 20 | PCM16 WAV, mono, 16 kHz | 30.00–63.45 seconds; 30,094,748 bytes total | Offline Microsoft David/Zira desktop TTS; two digital-silence cases |
| Video | 7 | H.264/yuv420p MP4, 640×480, 15 fps | 20 seconds each; 227,629 bytes total | Original procedural Pillow drawings encoded by local ffmpeg |

The ten audio conditions each occur twice: clear, slow, normal, fast, explicit fillers, repeated words, long pauses, short pauses, silence and seeded noisy speech. Scripts use interview introductions, project descriptions, teamwork and technical trade-offs. Noise seeds and exact inserted silence intervals are recorded. The slowest case is slightly above the approximate 60-second target. No human fluency or delivery scores were assigned.

The seven video conditions are `look_camera`, `look_down`, `look_side`, `head_turned`, `upright`, `slouch`, and `glances`. They are deliberately stylized illustrations. They verify decoding, dimensions, playback and initialization, and do not establish landmark, gaze or posture performance. No external footage was downloaded.

## Generation and manifests

Run `backend/.venv/Scripts/python.exe tools/generate_synthetic_fixtures.py` on Windows with the two installed speech voices. Use `--kind video` for video only. No cloud TTS/provider is used. Local voice/engine differences can affect bytes/timings; regenerate manifests with media. Seeded noise and procedural animations are deterministic for the recorded implementation.

Files are in `test_fixtures/synthetic/audio/` and `video/`. `audio_manifest.json` records source text, conditions, source/voice, duration, format, chunk/inserted-silence intervals and hashes. `video_manifest.csv` records format, behavior illustration, source, rights description, purpose and hashes. Chunk boundaries are known synthesis boundaries, not invented word alignments. Noise is added over the silence intervals in noisy fixtures, so those intervals are no longer zero-valued.

Only the generator, manifests and README are committed. All media are Git-ignored and separate from `ml/data` and human recordings. A clone without generated media explicitly skips the corresponding tests; such skips are not passes.

## Executed tests and limits

- All 20 audio files: hash, loading, WAV format/duration, zero-valued inserted silence where appropriate, actual ffmpeg normalization, temporary cleanup, API acceptance, response-schema validation and honest mock provenance. Half include explicitly synthetic numeric camera aggregates; this tests the contract, not webcam inference.
- Member A's real pure-Python lexical helpers process the source scripts for fillers and repeated phrases. Its pause constructor processes known synthesis chunk intervals. These are source/construction tests, not ASR/VAD detection accuracy.
- All seven videos: ffmpeg frame decoding plus browser playback, duration and dimensions. Playwright injects an MP4 capture stream solely through its test context; actual MediaPipe initialization and camera revocation pass. No production fixture-loader feature was added.
- Fixture backend file: **28 passed, 1 skipped**. The skip is real ASR, because its dependencies/checkpoints are unavailable. Video browser file: **8 passed**, included in the full 36-test browser suite.

Speech transcription, inferred word alignment, inferred pause/filler accuracy, real human webcam quality and multimodal classifier accuracy remain unverified. No skipped inference test is counted as a measured result.
