"""Real-model integration smoke test against the bundled user sample WAV."""

from __future__ import annotations

from pathlib import Path

import pytest

from ml.api import (
    _DELIVERY_MODEL,
    _normalize_explanation_impacts,
    _say_show_mismatch,
    process_audio,
)
from ml.models.delivery import score_delivery


def test_say_vs_show_requires_rubric_and_low_delivery_or_gaze() -> None:
    assert _say_show_mismatch(85, 45, False, None)
    assert _say_show_mismatch(85, 80, True, 30)
    assert not _say_show_mismatch(None, 20, False, None)
    assert not _say_show_mismatch(60, 20, False, None)
    assert not _say_show_mismatch(85, 80, False, None)


def test_explanation_impacts_are_normalized_shares() -> None:
    source = [
        {"feature": "fluency", "direction": "down", "impact": -6.0, "text": "down six points"},
        {"feature": "prosody", "direction": "up", "impact": 4.0, "text": "up four points"},
    ]
    normalized = _normalize_explanation_impacts(source)

    assert [item["impact"] for item in normalized] == [0.6, 0.4]
    assert all(0 <= item["impact"] <= 1 for item in normalized)
    assert [item["direction"] for item in normalized] == ["down", "up"]
    assert [item["text"] for item in normalized] == ["down six points", "up four points"]
    assert [item["impact"] for item in _normalize_explanation_impacts([
        {"impact": 0.0}, {"impact": 0.0},
    ])] == [0.0, 0.0]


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
    assert result["scores"]["delivery_overall"] is not None
    assert 0 <= result["scores"]["delivery_overall"] <= 100
    assert all(0 <= item["impact"] <= 1 for item in result["explanations"])
    assert result["webcam"]["enabled"] is False
    assert "camera_fusion_fixed_rule_not_learned" not in result["flags"]
    if "fusion_model_unavailable_fallback_mean" not in result["flags"]:
        expected, metadata = score_delivery(
            _DELIVERY_MODEL,
            {
                "fluency_score": result["scores"]["fluency"],
                "prosody_score": result["scores"]["prosody"],
                "filler_rate": result["audio_features"]["filler_rate"],
            },
            webcam_enabled=False,
        )
        assert metadata["variant"] == "audio_only"
        assert result["scores"]["delivery_overall"] == pytest.approx(expected)
        assert "delivery_explanations_from_simple_model" in result["flags"]
        assert result["explanations"]
