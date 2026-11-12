import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import app
from mock_ml import score_answer
from schemas import ScoreRequest


def test_mock_answer_has_complete_contract_and_valid_timestamps():
    response = score_answer(ScoreRequest(webcam_enabled=True))
    data = response.model_dump()

    assert data["simulated"] is True
    assert data["mode"] == "drill_5"
    assert {
        "session_id",
        "answer_id",
        "mode",
        "question_text",
        "target_skill",
        "difficulty",
        "duration_sec",
        "transcript",
        "words",
        "filler_events",
        "pause_events",
        "audio_features",
        "webcam",
        "scores",
        "explanations",
        "flags",
        "adaptive",
        "simulated",
        "relevance_basis",
        "content_feedback",
    } == data.keys()
    assert {
        "fluency",
        "prosody",
        "disfluency",
        "relevance",
        "structure",
        "delivery_overall",
        "eye_contact",
        "posture",
        "vocal_assertiveness",
        "vocal_energy",
    } == data["scores"].keys()
    assert {
        "wpm",
        "speech_ratio",
        "pause_ratio",
        "avg_pause_sec",
        "pitch_mean",
        "pitch_std",
        "energy_std",
        "jitter",
        "shimmer",
        "filler_rate",
        "repetition_rate",
    } == data["audio_features"].keys()
    assert {
        "enabled",
        "gaze_ratio",
        "head_pose_var",
        "posture_score",
        "away_events",
        "slouch_events",
    } == data["webcam"].keys()
    assert {"skill_ratings", "next_skill", "next_difficulty", "next_question_type"} == data["adaptive"].keys()
    assert all(0 <= rating <= 100 for rating in data["adaptive"]["skill_ratings"].values())
    assert all(0 <= explanation["impact"] <= 1 for explanation in data["explanations"])
    assert all(0 <= score <= 100 for score in data["scores"].values() if score is not None)
    assert len(data["words"]) > 0
    assert len(data["filler_events"]) >= 2
    assert len(data["pause_events"]) >= 1
    assert len(data["explanations"]) >= 3

    for event in data["words"] + data["filler_events"] + data["pause_events"]:
        assert 0 <= event["start"] < event["end"] <= data["duration_sec"]
    assert all(explanation["timestamp"] is None or 0 <= explanation["timestamp"] <= data["duration_sec"] for explanation in data["explanations"])
    assert all(event["end"] - event["start"] > 0.7 for event in data["pause_events"])
    word_events = {(word["word"], word["start"], word["end"]) for word in data["words"]}
    assert all((event["word"], event["start"], event["end"]) in word_events for event in data["filler_events"])
    assert all(
        explanation["timestamp"] is None
        or any(
            event["start"] == explanation["timestamp"]
            for event in data["words"] + data["pause_events"] + data["filler_events"]
        )
        for explanation in data["explanations"]
    )


def test_camera_off_nulls_all_webcam_metrics_and_camera_scores():
    response = score_answer(ScoreRequest(webcam_enabled=False))

    assert response.webcam.enabled is False
    assert response.webcam.model_dump(exclude={"enabled"}) == {
        "gaze_ratio": None,
        "head_pose_var": None,
        "posture_score": None,
        "away_events": None,
        "slouch_events": None,
    }
    assert response.scores.eye_contact is None
    assert response.scores.posture is None


def test_camera_on_includes_aggregate_metrics_and_camera_scores():
    response = score_answer(ScoreRequest(webcam_enabled=True))

    assert response.webcam.enabled is True
    assert response.webcam.gaze_ratio is not None
    assert response.webcam.posture_score is not None
    assert response.scores.eye_contact is not None
    assert response.scores.posture is not None


def test_all_practice_modes_are_supported():
    for mode in ("drill_5", "focus_15", "full_30"):
        response = score_answer(ScoreRequest(mode=mode))
        assert response.mode == mode


def test_health_and_scoring_endpoint():
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["ml_mode"] == "mock"
        assert "model_load_time_ms" in health.json()

        result = client.post("/api/score", json={"mode": "full_30", "webcam_enabled": True})
        assert result.status_code == 200
        body = result.json()
        assert body["mode"] == "full_30"
        assert body["webcam"]["enabled"] is True
        assert body["simulated"] is True
        for mode in ("drill_5", "focus_15", "full_30"):
            result = client.post("/api/score", json={"mode": mode})
            assert result.status_code == 200
            assert result.json()["mode"] == mode

        invalid = client.post("/api/score", json={"difficulty": 6})
        assert invalid.status_code == 422
