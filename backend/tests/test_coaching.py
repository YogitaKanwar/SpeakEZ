import json
import sys
import types
import uuid

from sqlalchemy import select

import database as db
from mock_ml import score_answer
from persistence import save_response
from schemas import ScoreRequest
from test_audio import wav_bytes
from test_persistence import client, headers


def test_different_skill_histories_choose_different_drills(client):
    auth = headers()
    session = client.post("/sessions", headers=auth, json={}).json()
    for ratings, expected in [({"fluency": 80, "structure": 40}, "structure"), ({"fluency": 30, "structure": 70}, "fluency")]:
        response = score_answer(ScoreRequest(session_id=session["id"], answer_id=str(uuid.uuid4())))
        response.adaptive.skill_ratings = ratings
        save_response(response, auth["X-User-ID"])
        drill = client.post("/next-drill", headers=auth, json={}).json()
        assert drill["next_skill"] == expected
        assert drill["source"] == "deterministic_fallback"
        assert drill["rating_source"] == "simulated"


def test_adaptive_member_a_boundary_and_invalid_fallback(client, monkeypatch):
    module = types.ModuleType("test_adaptive_module")
    module.next_drill = lambda state, mode: {"next_skill": "structure", "difficulty": 3, "question_text": "Describe a technical trade-off.", "reason": "Test adaptive decision"}
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setenv("ADAPTIVE_PROCESSOR", f"{module.__name__}:next_drill")
    auth = headers()
    assert client.post("/next-drill", headers=auth, json={}).json()["source"] == "member_a_adaptive"
    module.next_drill = lambda state, mode: {"difficulty": 99}
    from ml_service import load_processor
    load_processor.cache_clear()
    assert client.post("/next-drill", headers=auth, json={}).json()["source"] == "deterministic_fallback"


def test_retry_same_question_comparison_persists_and_checks_ownership(client):
    auth = headers()
    session = client.post("/sessions", headers=auth, json={}).json()
    before_id, after_id = str(uuid.uuid4()), str(uuid.uuid4())
    def upload(answer_id, **extra):
        return client.post("/answers", headers=auth, files={"audio": ("a.wav", wav_bytes(), "audio/wav")},
                           data={"metadata": json.dumps({"session_id": session["id"], "answer_id": answer_id, **extra})})
    assert upload(before_id).status_code == 200
    assert upload(after_id, retry_of=before_id).status_code == 200
    data = client.get(f"/answers/{after_id}/comparison", headers=auth).json()["comparison"]
    assert data["before_id"] == before_id
    assert all(value == 0 for value in data["deltas"].values())  # No invented improvement for fixed mock scores.
    assert data["simulated"] is True
    assert client.get(f"/answers/{after_id}/comparison", headers=headers()).status_code == 404
    assert upload(str(uuid.uuid4()), retry_of=before_id, question_text="A different question?").status_code == 422


def test_seed_demo_is_separate_idempotent_and_readable_only_by_owner(client):
    auth = headers()
    seeded = client.post("/demo/seed", headers=auth).json()
    assert seeded["created"] is True
    assert client.post("/demo/seed", headers=auth).json()["created"] is False
    assert client.get("/dashboard", headers=auth).json()["answers"] == []
    data = client.get("/dashboard?demo=true", headers=auth).json()
    assert data["sessions"] == 12 and len(data["trends"]) == 12
    assert data["streak"] == 12 and data["practice_seconds"] == 0
    assert data["demo_seconds"] == 384
    assert len(data["weakest_skills"]) == 3
    assert len(client.get("/dashboard?demo=true&camera=off", headers=auth).json()["answers"]) == 6
    sample = data["answers"][0]
    assert client.get(f"/sessions/{sample['session_id']}", headers=auth).status_code == 200
    assert client.get(f"/sessions/{sample['session_id']}", headers=headers()).status_code == 404
    assert client.get("/dashboard?demo=true", headers=headers()).json()["answers"] == []


def test_demo_ratings_never_change_normal_next_drill(client):
    auth = headers()
    before = client.post("/next-drill", headers=auth, json={}).json()
    client.post("/demo/seed", headers=auth)
    after = client.post("/next-drill", headers=auth, json={}).json()
    assert after == before


def test_measured_ratings_are_passed_to_next_drill_and_dashboard_without_simulation(client, monkeypatch):
    auth = headers()
    session = client.post("/sessions", headers=auth, json={}).json()
    for simulated, rating in [(True, 15), (False, 82)]:
        response = score_answer(ScoreRequest(session_id=session["id"], answer_id=str(uuid.uuid4())))
        response.simulated = simulated
        response.adaptive.skill_ratings = {"fluency": rating, "relevance": rating - 5}
        save_response(response, auth["X-User-ID"])
    received = []
    module = types.ModuleType("test_measured_adaptive")
    def next_drill(state, mode):
        received.append((state, mode))
        return {"next_skill": "fluency", "difficulty": 3, "question_text": "Describe your project.", "reason": "Measured skill history"}
    module.next_drill = next_drill
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setenv("ADAPTIVE_PROCESSOR", f"{module.__name__}:next_drill")
    result = client.post("/next-drill", headers=auth, json={"mode": "focus_15"}).json()
    assert result["rating_source"] == "measured"
    # These answers target self_introduction, which has no matching observed
    # score. Unrelated fluency/relevance ratings must not manufacture history.
    assert received == [({"skill_ratings": {"fluency": 82., "topic_match": 77.}, "score_source": "measured",
                          "skill_history": []}, "focus_15")]
    dashboard = client.get("/dashboard", headers=auth).json()
    assert dashboard["skill_source"] == "measured"
    assert dashboard["skill_ratings"] == {"fluency": 82, "topic_match": 77}
    assert all(trend["rubric_relevance"] is None for trend in dashboard["trends"])
