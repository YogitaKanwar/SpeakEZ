"""Contract smoke test on a generated ten-second WAV sample."""

from __future__ import annotations

import wave

import numpy as np
import pytest

from ml.features import audio_pipeline


def test_extract_ten_second_sample(monkeypatch, tmp_path) -> None:
    """Check fields, timestamps, rates and pause summaries without model downloads."""
    sample = tmp_path / "ten_seconds.wav"
    with wave.open(str(sample), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16_000)
        output.writeframes(np.zeros(160_000, dtype="<i2").tobytes())

    words = [
        {"word": "Um,", "start": 0.2, "end": 0.5},
        {"word": "I", "start": 0.6, "end": 0.8},
        {"word": "I", "start": 0.82, "end": 0.95},
        {"word": "know", "start": 1.0, "end": 1.2},
        {"word": "you", "start": 1.3, "end": 1.45},
        {"word": "know,", "start": 1.46, "end": 1.7},
        {"word": "I", "start": 1.75, "end": 1.85},
        {"word": "am", "start": 1.86, "end": 2.0},
        {"word": "I", "start": 3.0, "end": 3.1},
        {"word": "am", "start": 3.11, "end": 3.2},
        {"word": "actually.", "start": 4.0, "end": 4.4},
    ]
    monkeypatch.setattr(audio_pipeline, "_read_audio", lambda _path: (np.zeros(160_000, dtype=np.float32), 10.0))
    monkeypatch.setattr(audio_pipeline, "_transcribe", lambda _path, _question: ("Um, I I know you know, actually.", words))
    monkeypatch.setattr(audio_pipeline, "_vad_segments", lambda _audio: [(0.0, 2.0), (3.0, 5.0)])
    monkeypatch.setattr(audio_pipeline, "_acoustic_features", lambda _audio: {
        "pitch_mean": 52.0, "pitch_std": 2.0, "energy_std": 0.1, "jitter": 0.01, "shimmer": 0.03,
    })

    result = audio_pipeline.extract(sample, "Tell me about yourself")
    speech = result["speech"]
    features = result["audio_features"]

    assert len(speech["words"]) == 11
    assert [event["word"] for event in speech["filler_events"]] == ["Um,", "you know", "actually."]
    assert speech["pause_events"] == [
        {"start": 2.0, "end": 3.0},
        {"start": 3.2, "end": 4.0},
    ]
    assert features["speech_ratio"] == 0.4
    assert features["pause_ratio"] == 0.18
    assert features["avg_pause_sec"] == pytest.approx(0.9)
    assert features["filler_rate"] == 18.0
    assert features["repetition_rate"] == 12.0
    assert all(
        not (word["start"] < pause["end"] and word["end"] > pause["start"])
        for word in speech["words"]
        for pause in speech["pause_events"]
    )


def test_extract_rejects_very_short_wav(tmp_path) -> None:
    """Give a clear duration error before loading heavyweight audio libraries."""
    sample = tmp_path / "too_short.wav"
    with wave.open(str(sample), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16_000)
        output.writeframes(np.zeros(1_600, dtype="<i2").tobytes())

    with pytest.raises(ValueError, match="too short"):
        audio_pipeline._read_audio(sample)


def test_stored_transcript_path_skips_whisper(monkeypatch) -> None:
    """Dataset transcripts provide text counts while VAD/acoustics stay active."""
    monkeypatch.setattr(audio_pipeline, "_read_audio", lambda _path: (np.zeros(160_000, dtype=np.float32), 10.0))
    monkeypatch.setattr(audio_pipeline, "_vad_segments", lambda _audio: [(0.0, 4.0), (5.0, 10.0)])
    monkeypatch.setattr(audio_pipeline, "_acoustic_features", lambda _audio: {
        "pitch_mean": 50.0, "pitch_std": 1.0, "energy_std": 0.2, "jitter": 0.01, "shimmer": 0.02,
    })
    monkeypatch.setattr(
        audio_pipeline, "_transcribe",
        lambda *_args: (_ for _ in ()).throw(AssertionError("Whisper must not run for stored transcripts")),
    )

    parts = audio_pipeline.extract_from_transcript("stored.wav", "I am I am uh")
    assert parts["speech"]["transcript"] == "I am I am uh"
    assert parts["speech"]["words"] == []
    assert parts["speech"]["pause_events"] == [{"start": 4.0, "end": 5.0}]
    assert parts["audio_features"]["filler_rate"] == 6.0
    assert parts["audio_features"]["repetition_rate"] == 6.0
