"""Real-model integration smoke test against the bundled user sample WAV."""

from __future__ import annotations

from pathlib import Path

import pytest

from ml.api import process_audio


def test_process_audio_on_myclip_matches_frozen_shape() -> None:
    sample = Path(__file__).resolve().parents[1] / "samples" / "myclip.wav"
    if not sample.is_file():
        pytest.skip("ml/samples/myclip.wav is not available")

    result = process_audio(
        str(sample),
        device="cuda" if __import__("torch").cuda.is_available() else "cpu",
        compute_type="float16" if __import__("torch").cuda.is_available() else "int8",
        metadata={
            "session_id": "integration-session",
            "answer_id": "integration-answer",
            "mode": "drill_5",
            "question_text": "Tell me about yourself.",
            "target_skill": "fluency",
            "difficulty": 2,
            "webcam_enabled": False,
            "webcam_metrics": None,
        },
        assess_answer=lambda _transcript: {
            "score": None,
            "relevance_rubric_score": None,
            "relevance_rubric_reason": None,
        },
    )

    assert set(result) == {
        "speech", "audio_features", "duration_sec", "scores", "webcam",
        "explanations", "adaptive", "flags", "simulated", "relevance_basis",
    }
    assert result["simulated"] is False
    assert result["speech"]["transcript"]
    assert set(result["audio_features"]) == {
        "wpm", "speech_ratio", "pause_ratio", "avg_pause_sec", "pitch_mean",
        "pitch_std", "energy_std", "jitter", "shimmer", "filler_rate", "repetition_rate",
    }
    assert 0 <= result["scores"]["fluency"] <= 100
    assert 0 <= result["scores"]["prosody"] <= 100
    assert result["scores"]["relevance"] is None
    assert any(flag in result["flags"] for flag in (
        "relevance_topic_match_on_topic", "relevance_topic_match_off_topic",
    ))
    assert "relevance_needs_rubric" in result["flags"]
    assert "relevance" not in result["adaptive"]["skill_ratings"]
    assert result["scores"]["delivery_overall"] == pytest.approx(
        (result["scores"]["fluency"] + result["scores"]["prosody"]) / 2.0
    )
