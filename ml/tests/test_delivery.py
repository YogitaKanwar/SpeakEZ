"""Tests for simple live delivery models and their camera-off behaviour."""

import pytest

from ml.models.delivery import explain_delivery, score_delivery


def _bundle():
    return {
        "model_name": "calibrated_mean_filler_penalty",
        "coefficients": {
            "intercept": 10.0,
            "fluency_score": 0.4,
            "prosody_score": 0.4,
            "filler_rate": -1.5,
        },
        "training_mean": {"fluency_score": 60.0, "prosody_score": 70.0, "filler_rate": 2.0},
    }


def test_delivery_model_uses_coefficients_and_explains_filler_timestamp() -> None:
    bundle = _bundle()
    features = {"fluency_score": 65.0, "prosody_score": 75.0, "filler_rate": 4.0}
    score, metadata = score_delivery(bundle, features, webcam_enabled=False)
    explanations = explain_delivery(
        bundle, features, filler_events=[{"word": "um", "start": 3.25, "end": 3.5}],
    )
    assert score == pytest.approx(10 + 0.4 * 65 + 0.4 * 75 - 1.5 * 4)
    assert metadata["variant"] == "audio_only"
    filler = next(item for item in explanations if item["feature"] == "filler_rate")
    assert filler["impact"] < 0
    assert filler["timestamp"] == 3.25


def test_delivery_camera_is_ignored_when_webcam_is_disabled() -> None:
    bundle = _bundle()
    values = {"fluency_score": 60, "prosody_score": 70, "filler_rate": 2}
    audio, _ = score_delivery(bundle, values, webcam_enabled=False)
    supplied_but_disabled, metadata = score_delivery(
        bundle, values, webcam_enabled=False, gaze_ratio=0.0, posture_score=0.0,
    )
    assert supplied_but_disabled == pytest.approx(audio)
    assert metadata["variant"] == "audio_only"


def test_camera_blend_metadata_says_rule_not_learned() -> None:
    score, metadata = score_delivery(
        _bundle(), {"fluency_score": 60, "prosody_score": 70, "filler_rate": 2},
        webcam_enabled=True, gaze_ratio=0.8, posture_score=0.6,
    )
    assert score is not None
    assert metadata["variant"] == "audio_plus_camera"
    assert metadata["camera_weight_source"] == "fixed_rule_config_not_learned"
