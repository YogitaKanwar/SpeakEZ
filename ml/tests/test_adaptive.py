"""Contract and trend checks for Elo-based adaptive practice."""

from __future__ import annotations

import pytest

from ml.models import adaptive
from ml.models.adaptive import (
    SKILLS,
    EARLY_K_FACTOR,
    LATE_K_FACTOR,
    adaptive_recommendation,
    choose_difficulty,
    next_drill,
    plan_drill,
    state_from_history,
    update_elo_ratings,
    update_user_state,
)
from ml.tools.simulate_adaptive import simulate


def test_elo_updates_scores_and_skips_camera_skill_when_webcam_off() -> None:
    initial = {skill: 1000.0 for skill in SKILLS}
    updated = update_elo_ratings(
        initial,
        {"fluency": 90, "eye_contact": 10, "relevance": None},
        difficulty=2,
        webcam_enabled=False,
    )
    assert updated["fluency"] > initial["fluency"]
    assert updated["eye_contact"] == initial["eye_contact"]
    assert updated["relevance"] == initial["relevance"]


def test_early_k_is_larger_than_later_k() -> None:
    ratings = {skill: 1000.0 for skill in SKILLS}
    early = update_elo_ratings(
        ratings, {"fluency": 90}, 2, webcam_enabled=False,
        answers_by_skill={"fluency": 0},
    )
    later = update_elo_ratings(
        ratings, {"fluency": 90}, 2, webcam_enabled=False,
        answers_by_skill={"fluency": 10},
    )
    assert EARLY_K_FACTOR > LATE_K_FACTOR
    assert early["fluency"] - 1000 == pytest.approx(2 * (later["fluency"] - 1000))


def test_two_answer_streak_moves_difficulty_one_step() -> None:
    state = {
        "elo_ratings": {"fluency": 1000.0},
        "difficulty_by_skill": {"fluency": 2},
        "difficulty_streaks": {"fluency": {"above": 0, "below": 0}},
    }
    state = update_user_state(state, {"fluency": 85}, 2, webcam_enabled=False)
    assert state["difficulty_by_skill"]["fluency"] == 2
    state = update_user_state(state, {"fluency": 82}, 2, webcam_enabled=False)
    assert state["difficulty_by_skill"]["fluency"] == 3

    for boundary, score in ((1, 10.0), (5, 95.0)):
        bounded = {
            "elo_ratings": {"fluency": 1000.0},
            "difficulty_by_skill": {"fluency": boundary},
            "difficulty_streaks": {"fluency": {"above": 0, "below": 0}},
        }
        bounded = update_user_state(bounded, {"fluency": score}, boundary, webcam_enabled=False)
        bounded = update_user_state(bounded, {"fluency": score}, boundary, webcam_enabled=False)
        assert bounded["difficulty_by_skill"]["fluency"] == boundary


def test_next_drill_matches_backend_callable_shape_and_mode_counts() -> None:
    state = {"skill_ratings": {}, "score_source": "measured"}
    decision = next_drill(state, "focus_15")
    assert set(decision) == {"next_skill", "difficulty", "question_text", "reason"}
    assert decision["next_skill"] in SKILLS[:-1]
    assert 1 <= decision["difficulty"] <= 5
    assert len(decision["question_text"]) >= 5
    assert "15" in decision["reason"]
    assert len(plan_drill(state, "drill_5")) == 1
    assert len(plan_drill(state, "focus_15")) == 3
    assert len(plan_drill(state, "full_30")) == 6
    adaptive = adaptive_recommendation(state, "drill_5")
    assert set(adaptive) == {
        "skill_ratings", "next_skill", "next_difficulty", "next_question_type",
    }


def test_difficulty_rises_for_improving_user() -> None:
    rows = simulate()
    improving = [row for row in rows if row["profile"] == "improving"]
    assert choose_difficulty(1000.0) == 2
    assert improving[-1]["difficulty_mean"] > improving[0]["difficulty_mean"]
    assert all(row["difficulty_min"] >= 1 for row in rows if row["profile"] == "weak")
    assert all(row["difficulty_max"] <= 5 for row in rows if row["profile"] == "strong")


def test_null_relevance_is_not_rated_or_selected() -> None:
    state = {
        "elo_ratings": {"fluency": 1000.0, "structure": 1000.0,
                        "relevance": 800.0, "delivery": 1000.0,
                        "eye_contact": 1000.0},
        "skill_ratings": {"fluency": 50.0, "structure": 50.0,
                          "relevance": None, "delivery": 50.0},
        "scores": {"relevance": None},
        "webcam_enabled": False,
    }
    updated = update_user_state(
        state, {"relevance": None, "fluency": 80.0}, 2, webcam_enabled=False,
    )
    assert "relevance" not in updated["skill_ratings"]
    assert updated["elo_ratings"]["relevance"] == state["elo_ratings"]["relevance"]
    recommendation = adaptive_recommendation(state, "drill_5")
    assert "relevance" not in recommendation["skill_ratings"]
    assert recommendation["next_skill"] != "relevance"
    assert recommendation["next_skill"] != "eye_contact"
    backend_decision = next_drill(state, "drill_5")
    assert backend_decision["next_skill"] != "relevance"


def test_history_replay_matches_stepwise_updates() -> None:
    history = [
        {"skill": "fluency", "score": 86.0, "difficulty": 2, "timestamp": "2026-11-01T10:00:00+00:00"},
        {"skill": "fluency", "score": 82.0, "difficulty": 2, "timestamp": "2026-11-02T10:00:00+00:00"},
        {
            "skill": "structure", "rating": 61.0, "answer_id": "a3",
            "created_at": "2026-11-03T10:00:00+00:00",
            "response": {
                "scores": {"structure": 61.0}, "difficulty": 2,
                "webcam": {"enabled": False}, "relevance_basis": "topic_match",
            },
        },
        {
            "skill": "topic_match", "rating": 20.0, "answer_id": "a3",
            "created_at": "2026-11-03T10:00:00+00:00",
            "response": {
                "scores": {"relevance": None}, "difficulty": 2,
                "webcam": {"enabled": False}, "relevance_basis": "topic_match",
            },
        },
    ]
    stepwise = {
        "elo_ratings": {skill: 1000.0 for skill in SKILLS},
        "answers_by_skill": {skill: 0 for skill in SKILLS},
        "difficulty_by_skill": {skill: 2 for skill in SKILLS},
        "difficulty_streaks": {skill: {"above": 0, "below": 0} for skill in SKILLS},
        "relevance_available": False,
    }
    for row in history:
        skill = row["skill"]
        if skill == "topic_match":
            continue
        score = row.get("score", row.get("response", {}).get("scores", {}).get(skill))
        if score is None:
            continue
        response = row.get("response", {})
        stepwise = update_user_state(
            stepwise, {skill: score}, row.get("difficulty", response.get("difficulty", 2)),
            webcam_enabled=bool(response.get("webcam", {}).get("enabled", row.get("webcam_enabled", False))),
        )

    replayed = state_from_history(history)
    for field in ("elo_ratings", "answers_by_skill", "difficulty_by_skill", "difficulty_streaks"):
        assert replayed[field] == stepwise[field]


def test_empty_history_returns_defaults() -> None:
    state = state_from_history([])
    assert state["elo_ratings"] == {skill: 1000.0 for skill in SKILLS}
    assert state["answers_by_skill"] == {skill: 0 for skill in SKILLS}
    assert state["difficulty_by_skill"] == {skill: 2 for skill in SKILLS}
    assert state["difficulty_streaks"] == {
        skill: {"above": 0, "below": 0} for skill in SKILLS
    }


def test_next_drill_replays_history_when_state_is_missing() -> None:
    history = [
        {"skill": "fluency", "score": 88, "difficulty": 2, "timestamp": "2026-11-01T00:00:00Z"},
        {"skill": "fluency", "score": 90, "difficulty": 2, "timestamp": "2026-11-02T00:00:00Z"},
    ]
    state = {"skill_history": history, "random_seed": 11, "webcam_enabled": False}
    decision = next_drill(state, "drill_5")
    assert decision["difficulty"] in range(1, 6)
    assert decision["next_skill"] in SKILLS[:-1]


def test_next_drill_falls_back_to_public_ratings_for_bare_history(monkeypatch, caplog) -> None:
    received = {}

    def choose_from_restored_ratings(ratings, webcam_enabled, rng, **kwargs):
        received.update(ratings)
        return "fluency"

    monkeypatch.setattr(adaptive, "_choose_skill", choose_from_restored_ratings)
    decision = adaptive.next_drill(
        {
            "skill_ratings": {"fluency": 70.0, "structure": 45.0, "relevance": None},
            "skill_history": [{
                "skill": "fluency", "rating": 65.0, "answer_id": "answer-1",
                "created_at": "2026-11-10T10:00:00+00:00",
            }],
            "webcam_enabled": False,
        },
        "drill_5",
    )

    assert set(decision) == {"next_skill", "difficulty", "question_text", "reason"}
    assert decision["next_skill"] == "fluency"
    assert decision["difficulty"] == 2
    assert "state rebuilt from ratings only" in decision["reason"].lower()
    assert received["fluency"] == pytest.approx(1080.0)
    assert "relevance" not in received or received["relevance"] == pytest.approx(1000.0)
    assert any("rebuilding adaptive state from ratings only" in record.message for record in caplog.records)
