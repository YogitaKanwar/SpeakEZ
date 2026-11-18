"""Small synthetic tests for audio fusion and the webcam-off rule."""

import numpy as np
import pandas as pd
import pytest

from ml.models.fusion import FEATURES, explain_fusion, fit_fusion_model, score_fusion


def _training_frame(n: int = 16) -> tuple[pd.DataFrame, np.ndarray]:
    rng = np.random.default_rng(12)
    frame = pd.DataFrame(rng.normal(size=(n, len(FEATURES))), columns=FEATURES)
    target = np.clip(50 + frame["fluency_score"] * 8 - frame["pause_ratio"] * 5, 0, 100)
    return frame, target.to_numpy()


def test_fusion_selects_at_most_five_features_and_explains_events() -> None:
    frame, target = _training_frame()
    bundle = fit_fusion_model(frame, target)
    assert len(bundle["selected_features"]) <= 5
    row = frame.iloc[0].to_dict()
    score, metadata = score_fusion(bundle, row, webcam_enabled=False)
    explanations = explain_fusion(
        bundle, row, filler_events=[{"word": "um", "start": 1.25, "end": 1.5}],
        pause_events=[{"start": 2.0, "end": 2.9}],
    )
    assert 0 <= score <= 100
    assert metadata["variant"] == "audio_only"
    assert len(explanations) <= 3
    assert all(set(item) == {"feature", "direction", "impact", "text", "timestamp"} for item in explanations)


def test_webcam_disabled_always_uses_audio_only_model() -> None:
    frame, target = _training_frame()
    bundle = fit_fusion_model(frame, target)
    values = frame.iloc[0].to_dict()
    plain_score, _ = score_fusion(bundle, values, webcam_enabled=False)
    score_with_unused_camera_values, metadata = score_fusion(
        bundle, values, webcam_enabled=False, gaze_ratio=0.0, posture_score=0.0,
    )
    assert score_with_unused_camera_values == pytest.approx(plain_score)
    assert metadata["variant"] == "audio_only"


def test_webcam_rule_is_fixed_and_labeled_not_learned() -> None:
    frame, target = _training_frame()
    bundle = fit_fusion_model(frame, target)
    score, metadata = score_fusion(
        bundle, frame.iloc[0].to_dict(), webcam_enabled=True,
        gaze_ratio=0.8, posture_score=0.6,
    )
    assert score is not None
    assert metadata["variant"] == "audio_plus_camera"
    assert metadata["camera_weight_source"] == "fixed_rule_config_not_learned"
