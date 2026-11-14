# Synthetic QA fixtures

These locally generated assets test transport, media decoding and UI behavior. They are not real participants, training data, performance labels, or evidence of speech/gaze/posture accuracy.

Generate from the repository root on Windows with installed Microsoft David/Zira desktop voices:

```powershell
backend/.venv/Scripts/python.exe tools/generate_synthetic_fixtures.py
```

Use `--kind video` to generate only the portable procedural animations. Audio requires Windows System.Speech and installed voices; generation may require an unrestricted local process. Pillow and imageio-ffmpeg are in the recorded backend environment. The script never downloads recordings or calls a cloud TTS provider.

- `audio/`: 20 mono PCM16 WAVs at 16 kHz, 30.00–63.45 seconds, approximately 30.1 MB total.
- `video/`: seven original 640×480, 15 fps, 20-second H.264/yuv420p MP4s, approximately 228 KB total.
- `audio_manifest.json`: source scripts, condition, voice, seeded-noise parameters, duration, known inserted silence/chunk intervals and SHA-256.
- `video_manifest.csv`: behavior illustration, generation method, format, duration, intended testing purpose and SHA-256.

Media directories are ignored by Git. Only scripts, manifests and documentation are committed. Regeneration is deterministic for fixed local speech engines/voices; different Windows voice versions can change timings and hashes. Regenerate the manifests with the media. Silence intervals describe inserted sample boundaries, not inferred speech pauses; noisy fixtures deliberately add noise over those intervals. Chunk bounds are not word alignments.

Run `backend/.venv/Scripts/python.exe -m pytest backend/tests/test_synthetic_fixtures.py -q`, then `cd frontend; npx.cmd playwright test tests/synthetic-video.spec.ts`. Fresh clones without generated media explicitly skip those asset-dependent tests. The optional real ASR test requires the actual inference dependencies and cached checkpoints; its skip must not be reported as a pass.
