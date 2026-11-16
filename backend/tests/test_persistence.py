import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select

import database as db
import main
from test_audio import wav_bytes


@pytest.fixture
def client(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.sqlite'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(db, "engine", engine)
    with TestClient(main.app) as connection:
        yield connection
    engine.dispose()


def headers():
    return {"X-User-ID": str(uuid.uuid4())}


def test_persist_audio_refresh_dashboard_and_skills(client):
    auth = headers()
    session = client.post("/sessions", headers=auth, json={"mode": "focus_15"}).json()
    metadata = {"session_id": session["id"], "answer_id": str(uuid.uuid4()), "mode": "focus_15"}
    response = client.post("/answers", headers=auth, files={"audio": ("answer.wav", wav_bytes(), "audio/wav")}, data={"metadata": json.dumps(metadata)})
    assert response.status_code == 200, response.text
    assert response.json()["transcript"] == ""
    saved = client.get(f"/sessions/{session['id']}", headers=auth).json()
    assert saved["answers"][0]["response"] == response.json()
    db.init_db()  # restarting must not replace existing tables/data
    assert client.get(f"/sessions/{session['id']}", headers=auth).json()["answers"] == saved["answers"]
    dashboard = client.get("/dashboard", headers=auth).json()
    assert dashboard["sessions"] == 1
    assert dashboard["practice_seconds"] == 1.25
    assert dashboard["skill_ratings"]
    assert client.post("/next-drill", headers=auth).json()["source"] == "deterministic_fallback"
    with db.connection() as connection:
        assert len(connection.scalars(select(db.SkillHistory)).all()) == 3


def test_anonymous_ownership_and_validation(client):
    auth = headers()
    created = client.post("/sessions", headers=auth, json={}).json()
    assert client.get(f"/sessions/{created['id']}", headers=headers()).status_code == 404
    assert client.get("/dashboard").status_code == 400
    assert client.post("/sessions", headers={"X-User-ID": "bad"}, json={}).status_code == 400
    assert client.post("/sessions", headers=auth, json={"mode": "bad"}).status_code == 422


def test_demo_samples_do_not_pollute_recording_totals_or_skills(client):
    auth = headers()
    created = client.post("/sessions", headers=auth, json={}).json()
    response = client.post("/api/score", headers=auth, json={"session_id": created["id"], "answer_id": str(uuid.uuid4())})
    assert response.status_code == 200, response.text
    assert client.get("/dashboard", headers=auth).json()["answers"] == []
    dashboard = client.get("/dashboard?include_demo=true", headers=auth).json()
    assert dashboard["answers"][0]["origin"] == "sample"
    assert dashboard["practice_seconds"] == 0
    assert dashboard["skill_ratings"] == {}


def test_real_mode_failure_does_not_persist_a_fake_answer(client, monkeypatch):
    import ml_service
    auth = headers()
    created = client.post("/sessions", headers=auth, json={}).json()
    monkeypatch.setattr(main, "ML_MODE", "real")
    monkeypatch.setattr(ml_service, "ML_PROCESSOR", "missing_member_a:process_audio")
    response = client.post("/answers", headers=auth, files={"audio": ("answer.wav", wav_bytes(), "audio/wav")},
                           data={"metadata": json.dumps({"session_id": created["id"]})})
    assert response.status_code == 503
    assert client.get(f"/sessions/{created['id']}", headers=auth).json()["answers"] == []


def test_browser_webcam_metrics_and_camera_off_contract(client):
    auth = headers()
    created = client.post("/sessions", headers=auth, json={"camera_enabled": True}).json()
    metrics = {"enabled": True, "gaze_ratio": .8, "head_pose_var": .02, "posture_score": .9,
               "away_events": [{"start": .1, "end": .9}], "slouch_events": []}
    metadata = {"session_id": created["id"], "answer_id": str(uuid.uuid4()), "webcam_enabled": True, "webcam_metrics": metrics}
    response = client.post("/answers", headers=auth, files={"audio": ("a.wav", wav_bytes(), "audio/wav")}, data={"metadata": json.dumps(metadata)})
    assert response.status_code == 200, response.text
    assert response.json()["webcam"] == metrics
    assert response.json()["scores"]["eye_contact"] == 80
    assert "webcam_browser_estimates" in response.json()["flags"]
    metadata["webcam_enabled"] = False
    assert client.post("/answers", headers=auth, files={"audio": ("a.wav", wav_bytes(), "audio/wav")}, data={"metadata": json.dumps(metadata)}).status_code == 422


@pytest.mark.parametrize("field,value", [("gaze_ratio", None), ("head_pose_var", float("inf"))])
def test_incomplete_or_nonfinite_camera_aggregates_are_422(client, field, value):
    auth = headers()
    session = client.post("/sessions", headers=auth, json={"camera_enabled": True}).json()
    metrics = {"enabled": True, "gaze_ratio": .8, "head_pose_var": .02, "posture_score": .9, "away_events": [], "slouch_events": []}
    metrics[field] = value
    response = client.post("/answers", headers=auth, files={"audio": ("a.wav", wav_bytes(), "audio/wav")},
                           data={"metadata": json.dumps({"session_id": session["id"], "webcam_enabled": True, "webcam_metrics": metrics})})
    assert response.status_code == 422


def test_gaze_only_calibration_preserves_unavailable_posture(client):
    auth = headers()
    session = client.post("/sessions", headers=auth, json={"camera_enabled": True}).json()
    metrics = {"enabled": True, "gaze_ratio": .8, "head_pose_var": .02,
               "posture_score": None, "away_events": [], "slouch_events": None}
    metadata = {"session_id": session["id"], "webcam_enabled": True, "webcam_metrics": metrics}
    response = client.post("/answers", headers=auth, files={"audio": ("a.wav", wav_bytes(), "audio/wav")},
                           data={"metadata": json.dumps(metadata)})
    assert response.status_code == 200, response.text
    assert response.json()["scores"]["eye_contact"] == 80
    assert response.json()["scores"]["posture"] is None
    assert response.json()["webcam"] == metrics
    metrics["slouch_events"] = []
    response = client.post("/answers", headers=auth, files={"audio": ("a.wav", wav_bytes(), "audio/wav")},
                           data={"metadata": json.dumps(metadata)})
    assert response.status_code == 422
