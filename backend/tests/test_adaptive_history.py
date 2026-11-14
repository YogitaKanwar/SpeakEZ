import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import coaching
import database as db
from adaptive_history import history_row
from mock_ml import score_answer
from persistence import save_response
from schemas import ScoreRequest
from test_persistence import client, headers


TIMESTAMP = "2026-11-14T10:30:00Z"
DECISION = {"next_skill": "structure", "difficulty": 4,
            "question_text": "Explain this exact trade-off: latency versus reliability?",
            "reason": "Selected by Member A."}


def response(**changes):
    return {"target_skill": "fluency", "scores": {"fluency": 72, "structure": 19},
            "difficulty": 3, **changes}


def insert_answer(session_id, answer_id, payload, timestamp=TIMESTAMP, *, raw=False, origin="recording"):
    with db.connection() as connection:
        connection.execute(text("INSERT INTO answers (id, session_id, origin, response, created_at) "
                                "VALUES (:id, :session_id, :origin, :response, :created_at)"),
                           {"id": answer_id, "session_id": session_id, "origin": origin,
                            "response": payload if raw else json.dumps(payload), "created_at": timestamp})
        connection.commit()


def spy_engine(monkeypatch):
    engine = Mock(return_value=DECISION)
    monkeypatch.setattr(coaching, "load_processor", Mock(return_value=engine))
    return engine


def test_owned_history_is_chronological_and_preserves_engine_question(client, monkeypatch):
    auth, other = headers(), headers()
    first = client.post("/sessions", headers=auth, json={}).json()["id"]
    second = client.post("/sessions", headers=auth, json={}).json()["id"]
    other_session = client.post("/sessions", headers=other, json={}).json()["id"]
    insert_answer(second, "z-latest", response(target_skill="structure", scores={"fluency": 99, "structure": 64}),
                  "2026-11-14T11:00:00+00:00")
    # Equal instants in different formats must use answer ID as the tie breaker.
    insert_answer(first, "b-middle", json.dumps(response(scores={"fluency": "73.5"}, difficulty="2")),
                  "2026-11-14T10:30:00")
    insert_answer(second, "a-middle", response(scores={"fluency": 70}), "2026-11-14T10:30:00Z")
    # Lexically later than 10:30, but chronologically earlier after UTC conversion.
    insert_answer(first, "earliest", response(scores={"fluency": 60}), "2026-11-14T12:00:00+02:00")
    insert_answer(other_session, "other-user", response(scores={"fluency": 1}))
    insert_answer(first, "sample", response(scores={"fluency": 2}), origin="sample")
    engine = spy_engine(monkeypatch)
    # No backend question selection may run for a valid engine decision.
    monkeypatch.setattr(coaching, "bank_questions", Mock(side_effect=AssertionError("Question replaced")))
    bank = Path(coaching.__file__).with_name("questions.json")
    original_bank = bank.read_bytes()
    result = client.post("/next-drill", headers=auth, json={"mode": "focus_15"})
    assert result.status_code == 200
    assert result.json() == {**DECISION, "source": "member_a_adaptive", "rating_source": "simulated"}
    engine.assert_called_once()
    state, mode = engine.call_args.args
    assert mode == "focus_15"
    assert state["skill_ratings"] == {} and state["score_source"] == "simulated"
    history = state["skill_history"]
    assert history == [
        {"skill": "fluency", "score": 60., "difficulty": 3, "created_at": "2026-11-14T10:00:00.000000Z"},
        {"skill": "fluency", "score": 70., "difficulty": 3, "created_at": "2026-11-14T10:30:00.000000Z"},
        {"skill": "fluency", "score": 73.5, "difficulty": 2, "created_at": "2026-11-14T10:30:00.000000Z"},
        {"skill": "structure", "score": 64., "difficulty": 3, "created_at": "2026-11-14T11:00:00.000000Z"},
    ]
    assert all(set(row) == {"skill", "score", "difficulty", "created_at"} for row in history)
    assert bank.read_bytes() == original_bank
    # The other user can see only their own answer, even with identical timestamps.
    assert client.post("/next-drill", headers=other, json={}).status_code == 200
    assert [row["score"] for row in engine.call_args.args[0]["skill_history"]] == [1.]


def test_new_user_has_empty_history_and_identity_is_required(client, monkeypatch):
    engine = spy_engine(monkeypatch)
    assert client.post("/next-drill", headers=headers(), json={}).status_code == 200
    assert engine.call_args.args == ({"skill_ratings": {}, "score_source": "simulated", "skill_history": []}, "drill_5")
    assert client.post("/next-drill", json={}).status_code == 400
    assert client.post("/next-drill", headers={"X-User-ID": "bad"}, json={}).status_code == 400
    assert engine.call_count == 1


def test_saved_score_response_supplies_observations_instead_of_running_ratings(client, monkeypatch):
    auth = headers()
    session = client.post("/sessions", headers=auth, json={}).json()["id"]
    saved = score_answer(ScoreRequest(session_id=session, answer_id="saved-answer", target_skill="structure", difficulty=4))
    saved.adaptive.skill_ratings = {"structure": 12}
    save_response(saved, auth["X-User-ID"])
    engine = spy_engine(monkeypatch)
    assert client.post("/next-drill", headers=auth, json={}).status_code == 200
    state = engine.call_args.args[0]
    assert state["skill_ratings"] == {"structure": 12}
    assert len(state["skill_history"]) == 1
    assert state["skill_history"][0]["skill"] == "structure"
    assert state["skill_history"][0]["score"] == saved.scores.structure
    assert state["skill_history"][0]["score"] != 12
    assert state["skill_history"][0]["difficulty"] == 4


@pytest.mark.parametrize("payload", [
    None, {}, [], 12, "not json", "null", "[]", "{bad json",
    response(target_skill=None), response(target_skill=""), response(target_skill=[]),
    response(target_skill="self_introduction"),  # Unrelated scores cannot supply the target skill.
    response(scores=None), response(scores="72"), response(scores=[]), response(scores={}),
    response(difficulty=None), response(difficulty="bad"), response(difficulty=True),
    response(difficulty=0), response(difficulty=6), response(difficulty=2.5),
    response(difficulty="NaN"), response(difficulty="Infinity"),
    *[response(scores={"fluency": score}) for score in
      [None, "bad", True, [], {}, -1, 101, "NaN", "Infinity", "-Infinity", "1e10000"]],
    response(simulated="false"), response(simulated=1),
])
def test_malformed_or_incomplete_history_is_skipped(payload):
    assert history_row(payload, TIMESTAMP, "simulated") is None


@pytest.mark.parametrize("timestamp", [None, "", "bad", "2026-13-01", "9999-12-31T23:59:59-12:00"])
def test_invalid_timestamps_are_skipped(timestamp):
    assert history_row(response(), timestamp, "simulated") is None


@pytest.mark.parametrize("score,difficulty", [(0, 1), (100, 5), ("0.5", "3.0"), (72.25, 2)])
def test_valid_legacy_values_are_preserved(score, difficulty):
    payload = response(scores={"fluency": score}, difficulty=difficulty)
    expected = {"skill": "fluency", "score": float(score), "difficulty": int(float(difficulty)),
                "created_at": "2026-11-14T10:30:00.000000Z"}
    for representation in (payload, json.dumps(payload), json.dumps(json.dumps(payload))):
        assert history_row(representation, TIMESTAMP, "simulated") == expected


def test_delivery_uses_its_persisted_score_alias():
    row = history_row(response(target_skill="delivery", scores={"delivery_overall": 81, "fluency": 20}),
                      TIMESTAMP, "measured")
    assert row["skill"] == "delivery" and row["score"] == 81


def test_corrupt_sqlite_json_cannot_crash_endpoint_or_change_saved_answers(client, monkeypatch):
    auth = headers()
    session = client.post("/sessions", headers=auth, json={}).json()["id"]
    for index, payload in enumerate([None, {}, [], "bad", response(scores=None), response(difficulty=9),
                                     response(scores={"fluency": "NaN"})]):
        insert_answer(session, f"bad-{index}", payload)
    insert_answer(session, "raw-invalid", "{invalid", raw=True)
    insert_answer(session, "deep-json", "[" * 2000, raw=True)
    insert_answer(session, "valid", response())
    insert_answer(session, "bad-timestamp", response(), "not-a-date")
    with db.connection() as connection:
        before = connection.execute(text("SELECT * FROM answers ORDER BY id")).all()
    engine = spy_engine(monkeypatch)
    assert client.post("/next-drill", headers=auth, json={}).status_code == 200
    history = engine.call_args.args[0]["skill_history"]
    assert len(history) == 1 and history[0]["score"] == 72
    with db.connection() as connection:
        assert connection.execute(text("SELECT * FROM answers ORDER BY id")).all() == before


def test_history_respects_selected_score_source_and_excludes_demo(client, monkeypatch):
    auth = headers()
    session = client.post("/sessions", headers=auth, json={}).json()["id"]
    for answer_id, payload in [("measured", response(simulated=False, scores={"fluency": 90})),
                               ("simulated", response(simulated=True, scores={"fluency": 30})),
                               ("legacy", response(scores={"fluency": 60}))]:
        insert_answer(session, answer_id, payload)
    with db.connection() as connection:
        connection.add(db.SkillRating(user_id=auth["X-User-ID"], skill="fluency", source="measured", rating=85))
        connection.commit()
    engine = spy_engine(monkeypatch)
    assert client.post("/demo/seed", headers=auth).status_code == 200
    for requested, source in [("auto", "measured"), ("measured", "measured"), ("simulated", "simulated")]:
        result = client.post("/next-drill", headers=auth, json={"source": requested})
        assert result.status_code == 200 and result.json()["rating_source"] == source
        state = engine.call_args.args[0]
        assert state["score_source"] == source
        assert len(state["skill_history"]) == 2  # Matching source plus unlabelled legacy record.
        assert [row["score"] for row in state["skill_history"]] == [60, 90 if source == "measured" else 30]
        assert state["skill_ratings"] == ({"fluency": 85} if source == "measured" else {})


@pytest.mark.parametrize("decision", [None, {}, {key: value for key, value in DECISION.items() if key != "question_text"},
                                      {**DECISION, "difficulty": 99}, {**DECISION, "question_text": ""}])
def test_invalid_engine_response_keeps_documented_fallback(client, monkeypatch, decision):
    engine = spy_engine(monkeypatch)
    engine.return_value = decision
    result = client.post("/next-drill", headers=headers(), json={})
    assert result.status_code == 200
    assert result.json()["source"] == "deterministic_fallback"
    assert result.json()["next_skill"] == "self_introduction"
    assert result.json()["question_text"] == "Tell me about yourself."


def test_unavailable_engine_keeps_fallback_with_malformed_history(client, monkeypatch):
    auth = headers()
    session = client.post("/sessions", headers=auth, json={}).json()["id"]
    insert_answer(session, "raw-invalid", "bad json", raw=True)
    monkeypatch.setattr(coaching, "load_processor", Mock(side_effect=ImportError("Missing engine")))
    result = client.post("/next-drill", headers=auth, json={})
    assert result.status_code == 200 and result.json()["source"] == "deterministic_fallback"


def test_real_adaptive_function_when_available(client, monkeypatch):
    if importlib.util.find_spec("ml.models") is None:
        pytest.skip("Member A's ml/models/adaptive.py is absent from origin/main and origin/ml/adaptive-engine")
    from ml.models.adaptive import next_drill

    # Exercise the real selector without importing ml.api's audio-model warmup.
    engine = Mock(wraps=next_drill)
    monkeypatch.setattr(coaching, "load_processor", Mock(return_value=engine))
    auth = headers()
    session = client.post("/sessions", headers=auth, json={}).json()["id"]
    for index, score in enumerate((72, 85, 91)):
        insert_answer(session, str(index), response(scores={"fluency": score}), f"2026-11-{11 + index}T10:00:00Z")
    result = client.post("/next-drill", headers=auth, json={})
    assert result.status_code == 200 and result.json()["source"] == "member_a_adaptive"
    assert len(engine.call_args.args[0]["skill_history"]) == 3
    assert 1 <= result.json()["difficulty"] <= 5
    assert result.json()["question_text"]
