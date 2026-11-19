"""Tests for camera capture parsing and contract aggregation."""

from pathlib import Path
import json

from ml.features.vision_capture import load_capture_data, predictions_to_webcam


def test_capture_loader_uses_csv_headers_and_deduplicates_exports() -> None:
    data_dir = Path(__file__).resolve().parents[1] / "data" / "capture"
    frame, headers, duplicate_count = load_capture_data(data_dir)
    assert frame.shape[0] > 0
    assert "gaze_x" in next(iter(headers.values()))
    assert {"bright", "dim"} == set(frame["lighting"])
    assert frame["person_group"].nunique() == 2
    assert duplicate_count >= 2


def test_predictions_make_contract_ratios_and_events() -> None:
    result = predictions_to_webcam([
        {"time_sec": 0, "on_camera": True, "upright": True, "yaw": 0.0},
        {"time_sec": 1, "on_camera": False, "upright": True, "yaw": 0.2},
        {"time_sec": 2, "on_camera": False, "upright": False, "yaw": 0.3},
        {"time_sec": 3, "on_camera": False, "upright": False, "yaw": 0.1},
        {"time_sec": 4, "on_camera": True, "upright": True, "yaw": 0.0},
    ], duration_sec=5)
    assert result["enabled"] is True
    assert result["gaze_ratio"] == 0.4
    assert result["posture_score"] == 0.6
    assert result["away_events"] == [{"start": 1.0, "end": 4.0}]
    assert result["slouch_events"] == [{"start": 2.0, "end": 4.0}]
    assert 0 <= result["head_pose_var"]


def test_exported_classifier_matches_browser_linear_schema() -> None:
    model_path = Path(__file__).resolve().parents[1] / "models" / "vision_classifier.json"
    model = json.loads(model_path.read_text(encoding="utf-8"))
    assert set(model) == {"version", "kind", "gaze_weights", "posture_weights", "gaze_bias", "posture_bias"}
    assert model["version"] == 1 and model["kind"] == "linear"
    assert model["gaze_weights"] == {}
    assert model["gaze_bias"] == 0
    assert set(model["posture_weights"]).issubset({"shoulder_tilt", "torso_lean", "pose_visible"})
    values = [*model["gaze_weights"].values(), *model["posture_weights"].values(), model["gaze_bias"], model["posture_bias"]]
    assert all(abs(value) <= 100 for value in values)
