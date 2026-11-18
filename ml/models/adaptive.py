"""Lightweight Elo-style skill adaptation and backend drill selection.

Ratings are carried in ``user_state``; this module keeps no per-user globals.
The backend stores its public ratings on a 0..100 scale. Callers that preserve
the full Elo state can pass it as ``elo_ratings`` (centered at 1000).
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import random
from typing import Any, Iterable, Mapping

_LOGGER = logging.getLogger(__name__)

SKILLS = ("fluency", "structure", "relevance", "delivery", "eye_contact")
START_RATING = 1000.0
EARLY_K_FACTOR = 48.0
LATE_K_FACTOR = 24.0
EARLY_ANSWER_COUNT = 10
K_FACTOR = EARLY_K_FACTOR
TARGET_SUCCESS = 0.70
EPSILON = 0.12
MODE_QUESTION_COUNTS = {"drill_5": 1, "focus_15": 3, "full_30": 6}

# Each item is kept local so next_drill is usable without external API calls.
_QUESTION_BANK: dict[str, tuple[str, ...]] = {
    "fluency": (
        "Give a clear, concise answer: what is one skill you use often?",
        "In about one minute, explain how you organize a busy week.",
    ),
    "structure": (
        "Describe a challenge you faced, what you did, and the result.",
        "Tell me about a project using the situation, action, and outcome.",
    ),
    "relevance": (
        "Why are you interested in this role, and what makes you a fit?",
        "Which experience best prepares you for the opportunity you want?",
    ),
    "delivery": (
        "Give a short pitch for an idea or project you care about.",
        "Explain one recommendation clearly to a non-specialist.",
    ),
    "eye_contact": (
        "Explain a recent accomplishment while looking toward the camera naturally.",
        "Introduce yourself in a few sentences while keeping a steady camera gaze.",
    ),
}
_QUESTION_TYPES = {
    "fluency": "concise_response",
    "structure": "behavioral_star",
    "relevance": "role_motivation",
    "delivery": "short_pitch",
    "eye_contact": "camera_introduction",
}


def question_count_for_mode(mode: str) -> int:
    """Return the configured question count for a practice mode."""
    try:
        return MODE_QUESTION_COUNTS[mode]
    except KeyError as exc:
        raise ValueError(f"Unsupported practice mode: {mode!r}") from exc


def _difficulty_rating(difficulty: int) -> float:
    if isinstance(difficulty, bool) or not isinstance(difficulty, int) or not 1 <= difficulty <= 5:
        raise ValueError("difficulty must be an integer from 1 to 5")
    # Each difficulty step is 150 Elo points; level 2 is a 70% target at 1000.
    return START_RATING + (int(difficulty) - 3) * 150.0


def expected_success(rating: float, difficulty: int) -> float:
    """Elo logistic probability for a skill rating at a question difficulty."""
    delta = (_difficulty_rating(difficulty) - float(rating)) / 400.0
    return 1.0 / (1.0 + 10.0 ** delta)


def choose_difficulty(rating: float, target_success: float = TARGET_SUCCESS) -> int:
    """Choose the 1..5 level whose expected success is closest to target."""
    if not 0.0 < target_success < 1.0:
        raise ValueError("target_success must be between zero and one")
    return min(
        range(1, 6),
        key=lambda level: (abs(expected_success(float(rating), level) - target_success), level),
    )


def _initial_elo(user_state: Mapping[str, Any] | None) -> dict[str, float]:
    state = user_state or {}
    provided = state.get("elo_ratings")
    if isinstance(provided, Mapping):
        result = {skill: START_RATING for skill in SKILLS}
        for skill in SKILLS:
            if skill in provided:
                value = float(provided[skill])
                if not math.isfinite(value):
                    raise ValueError(f"elo_ratings[{skill}] must be finite")
                result[skill] = value
        return result

    # Backend's persisted ratings are 0..100. Convert them to an Elo prior.
    public = state.get("skill_ratings", {})
    result = {skill: START_RATING for skill in SKILLS}
    if isinstance(public, Mapping):
        for skill in SKILLS:
            value = public.get(skill)
            if value is not None:
                score = float(value)
                if not math.isfinite(score) or not 0.0 <= score <= 100.0:
                    raise ValueError(f"skill_ratings[{skill}] must be in 0..100")
                result[skill] = 800.0 + 4.0 * score
    return result


def update_elo_ratings(
    elo_ratings: Mapping[str, float] | None,
    scores: Mapping[str, float | None],
    difficulty: int,
    *,
    webcam_enabled: bool,
    k_factor: float | None = None,
    answers_by_skill: Mapping[str, int] | None = None,
) -> dict[str, float]:
    """Apply Elo updates for available 0..100 scores; camera-off skips gaze."""
    if k_factor is not None and (not math.isfinite(float(k_factor)) or k_factor <= 0):
        raise ValueError("k_factor must be positive and finite")
    opponent = _difficulty_rating(difficulty)
    ratings: dict[str, float] = {}
    if elo_ratings:
        for skill in SKILLS:
            if skill in elo_ratings:
                ratings[skill] = float(elo_ratings[skill])
    for skill in SKILLS:
        if skill == "eye_contact" and not webcam_enabled:
            continue
        score = scores.get(skill)
        if score is None:
            continue
        ratings.setdefault(skill, START_RATING)
        actual = float(score) / 100.0
        if not math.isfinite(actual) or not 0.0 <= actual <= 1.0:
            raise ValueError(f"scores[{skill}] must be in 0..100 or None")
        expected = 1.0 / (1.0 + 10.0 ** ((opponent - ratings[skill]) / 400.0))
        count = int((answers_by_skill or {}).get(skill, 0))
        effective_k = float(k_factor) if k_factor is not None else (
            EARLY_K_FACTOR if count < EARLY_ANSWER_COUNT else LATE_K_FACTOR
        )
        ratings[skill] += effective_k * (actual - expected)
    return ratings


def elo_to_skill_ratings(elo_ratings: Mapping[str, float]) -> dict[str, float]:
    """Project Elo values into the backend's bounded 0..100 rating fields."""
    return {
        skill: round(min(100.0, max(0.0, (float(elo_ratings[skill]) - 800.0) / 4.0)), 2)
        for skill in SKILLS if skill in elo_ratings
    }


def update_user_state(
    user_state: Mapping[str, Any],
    scores: Mapping[str, float | None],
    difficulty: int,
    *,
    webcam_enabled: bool,
) -> dict[str, Any]:
    """Return updated Elo and backend-compatible ratings after one answer."""
    if not isinstance(user_state, Mapping):
        raise TypeError("user_state must be a mapping")
    counts = dict(user_state.get("answers_by_skill", {}))
    previous_elo = _initial_elo(user_state)
    elo = update_elo_ratings(
        previous_elo, scores, difficulty, webcam_enabled=webcam_enabled,
        answers_by_skill=counts,
    )
    # Keep the Elo estimate for a previously observed skill even when today's
    # score is null, but do not create a rating for an unavailable measure.
    for skill in SKILLS:
        if skill not in elo and skill in previous_elo:
            has_prior = skill in user_state.get("elo_ratings", {}) or skill in user_state.get("skill_ratings", {})
            if has_prior and not (skill == "eye_contact" and not webcam_enabled):
                elo[skill] = previous_elo[skill]

    difficulties = dict(user_state.get("difficulty_by_skill", {}))
    streaks = dict(user_state.get("difficulty_streaks", {}))
    for skill in SKILLS:
        score = scores.get(skill)
        if score is None or (skill == "eye_contact" and not webcam_enabled):
            continue
        counts[skill] = int(counts.get(skill, 0)) + 1
        if skill not in difficulties:
            difficulties[skill] = choose_difficulty(previous_elo.get(skill, START_RATING))
        state = streaks.get(skill, {})
        above, below = int(state.get("above", 0)), int(state.get("below", 0))
        value = float(score)
        if not math.isfinite(value) or not 0.0 <= value <= 100.0:
            raise ValueError(f"scores[{skill}] must be in 0..100 or None")
        if value > TARGET_SUCCESS * 100.0:
            above, below = above + 1, 0
        elif value < TARGET_SUCCESS * 100.0:
            below, above = below + 1, 0
        else:
            above = below = 0
        if above >= 2:
            difficulties[skill] = min(5, int(difficulties[skill]) + 1)
            above = below = 0
        elif below >= 2:
            difficulties[skill] = max(1, int(difficulties[skill]) - 1)
            above = below = 0
        streaks[skill] = {"above": above, "below": below}

    relevance_available = scores.get("relevance") is not None
    if "relevance" not in scores:
        relevance_available = _relevance_available(user_state)
    updated = dict(user_state)
    updated["elo_ratings"] = elo
    updated["skill_ratings"] = {
        skill: value for skill, value in elo_to_skill_ratings(elo).items()
        if (skill != "relevance" or relevance_available)
        and (skill != "eye_contact" or webcam_enabled or skill in user_state.get("elo_ratings", {}))
    }
    updated["relevance_available"] = relevance_available
    updated["answers_by_skill"] = counts
    updated["difficulty_by_skill"] = difficulties
    updated["difficulty_streaks"] = streaks
    return updated


def _row_mapping(row: Any) -> dict[str, Any]:
    """Convert a dict, pandas row, or SQLAlchemy model into a plain mapping."""
    if isinstance(row, Mapping):
        return dict(row)
    if hasattr(row, "_mapping"):
        return dict(row._mapping)
    if hasattr(row, "to_dict"):
        return dict(row.to_dict())
    if hasattr(row, "__dict__"):
        return {key: value for key, value in vars(row).items() if not key.startswith("_")}
    raise TypeError("Each history row must be a mapping or row-like object")


def _history_event(row: Mapping[str, Any]) -> dict[str, Any] | None:
    """Extract one skill event from a flat row or an Answer.response join."""
    source_skill = str(row.get("skill", ""))
    if source_skill == "topic_match":
        # Backend deliberately stores similarity-only results under this name.
        return None
    skill = "delivery" if source_skill == "delivery_overall" else source_skill
    if skill not in SKILLS:
        return None

    response = row.get("response", row.get("answer_response", row.get("answer")))
    if isinstance(response, Mapping) and "scores" not in response and isinstance(response.get("response"), Mapping):
        response = response["response"]
    if isinstance(response, str):
        try:
            response = json.loads(response)
        except json.JSONDecodeError as exc:
            raise ValueError("History response JSON is malformed") from exc
    if not isinstance(response, Mapping):
        response = {}
    scores = response.get("scores", {})
    if not isinstance(scores, Mapping):
        scores = {}

    score = row.get("score")
    if score is None:
        score_key = "delivery_overall" if skill == "delivery" else skill
        score = scores.get(score_key)
    if score is None and "scores" not in response:
        # Flat event rows use score. A backend SkillHistory.rating is a running
        # 0..100 rating, not the answer's observed score; never replay it as one.
        score = row.get("answer_score")
    if score is None:
        if "rating" in row and not response:
            raise ValueError(
                "Bare SkillHistory rows do not contain answer scores or difficulty. "
                "Join answer_id to answers.response before replay."
            )
        return None

    difficulty = row.get("difficulty", response.get("difficulty"))
    if difficulty is None:
        raise ValueError(
            "History row is missing difficulty. Join SkillHistory.answer_id to "
            "answers.response and include its difficulty."
        )
    timestamp = row.get("timestamp", row.get("created_at"))
    if timestamp is None:
        raise ValueError("History row is missing timestamp/created_at for chronological replay")

    basis = response.get("relevance_basis", row.get("relevance_basis"))
    if skill == "relevance" and basis not in (None, "rubric"):
        return None
    webcam = response.get("webcam", {})
    webcam_enabled = bool(row.get("webcam_enabled", webcam.get("enabled", skill == "eye_contact"))) if isinstance(webcam, Mapping) else bool(row.get("webcam_enabled", skill == "eye_contact"))
    return {
        "skill": skill,
        "score": float(score),
        "difficulty": int(difficulty),
        "timestamp": str(timestamp),
        "answer_id": str(row.get("answer_id", "")),
        "webcam_enabled": webcam_enabled,
        "relevance_basis": basis,
    }


def _default_replay_state() -> dict[str, Any]:
    return {
        "elo_ratings": {skill: START_RATING for skill in SKILLS},
        "answers_by_skill": {skill: 0 for skill in SKILLS},
        "difficulty_by_skill": {skill: choose_difficulty(START_RATING) for skill in SKILLS},
        "difficulty_streaks": {skill: {"above": 0, "below": 0} for skill in SKILLS},
        "relevance_available": False,
    }


def state_from_history(skill_history: Iterable[Any] | None) -> dict[str, Any]:
    """Replay ordered answer history through the same Elo/streak update rules.

    Flat records may contain ``skill``, ``score``, ``difficulty`` and
    ``timestamp``. SpeakEZ's actual SkillHistory rows contain ``skill``,
    ``rating``, ``answer_id`` and ``created_at``; to replay those rows, join
    ``answer_id`` to Answer.response and include it as ``response``. The stored
    ``rating`` alone is not treated as an answer score.
    """
    state = _default_replay_state()
    rows = [_row_mapping(row) for row in (skill_history or [])]
    events = [event for row in rows if (event := _history_event(row)) is not None]
    events.sort(key=lambda event: (event["timestamp"], event["answer_id"], event["skill"]))
    for event in events:
        state = update_user_state(
            state,
            {event["skill"]: event["score"]},
            event["difficulty"],
            webcam_enabled=event["webcam_enabled"],
        )
    return {
        "elo_ratings": state["elo_ratings"],
        "answers_by_skill": state["answers_by_skill"],
        "difficulty_by_skill": state["difficulty_by_skill"],
        "difficulty_streaks": state["difficulty_streaks"],
    }


def _user_state_with_history(user_state: Mapping[str, Any]) -> dict[str, Any]:
    """Fill missing adaptive state by replaying the provided answer history."""
    result = dict(user_state)
    required = (
        "elo_ratings", "answers_by_skill", "difficulty_by_skill", "difficulty_streaks",
    )
    if any(result.get(key) is None for key in required):
        history = list(result.get("skill_history", result.get("history", [])) or [])
        result["skill_history"] = history
        try:
            replayed = state_from_history(history)
        except ValueError as exc:
            _LOGGER.warning(
                "Could not replay skill_history (%s); rebuilding adaptive state from ratings only.",
                str(exc),
            )
            replayed = _default_replay_state()
            replayed["elo_ratings"] = _initial_elo({"skill_ratings": result.get("skill_ratings", {})})
            for key in required:
                result[key] = replayed[key]
            public = result.get("skill_ratings", {})
            result["relevance_available"] = (
                isinstance(public, Mapping) and public.get("relevance") is not None
            )
            result["_state_rebuilt_from_ratings_only"] = True
            return result
        if not history and not result.get("elo_ratings") and result.get("skill_ratings"):
            replayed["elo_ratings"] = _initial_elo(result)
        for key in required:
            if result.get(key) is None:
                result[key] = replayed[key]
        if "relevance_available" not in result:
            public = result.get("skill_ratings", {})
            result["relevance_available"] = (
                public.get("relevance") is not None if isinstance(public, Mapping) and "relevance" in public
                else replayed["answers_by_skill"].get("relevance", 0) > 0
            )
    return result


def _stable_rng(user_state: Mapping[str, Any], mode: str, salt: str = "") -> random.Random:
    explicit = user_state.get("random_seed")
    if explicit is not None:
        seed_text = f"{explicit}|{mode}|{salt}"
    else:
        seed_text = jsonable_state(user_state) + f"|{mode}|{salt}"
    seed = int.from_bytes(hashlib.sha256(seed_text.encode("utf-8")).digest()[:8], "big")
    return random.Random(seed)


def jsonable_state(user_state: Mapping[str, Any]) -> str:
    """Stable state signature used to make recommendations reproducible."""
    ratings = user_state.get("elo_ratings") or user_state.get("skill_ratings") or {}
    return "|".join(f"{key}:{ratings[key]}" for key in sorted(ratings))


def _relevance_available(user_state: Mapping[str, Any]) -> bool:
    """Treat absent/null rubric relevance as unavailable for rating/selection."""
    if "relevance_available" in user_state:
        return bool(user_state["relevance_available"])
    scores = user_state.get("scores")
    if isinstance(scores, Mapping) and "relevance" in scores:
        return scores.get("relevance") is not None
    ratings = user_state.get("skill_ratings")
    if isinstance(ratings, Mapping) and "relevance" in ratings:
        return ratings.get("relevance") is not None
    elo = user_state.get("elo_ratings")
    return isinstance(elo, Mapping) and "relevance" in elo


def _eligible_skills(elo_ratings: Mapping[str, float], webcam_enabled: bool) -> list[str]:
    return [skill for skill in SKILLS if skill != "eye_contact" or webcam_enabled]


def _choose_skill(
    ratings: Mapping[str, float], webcam_enabled: bool, rng: random.Random,
    *, relevance_available: bool = False,
    epsilon: float = EPSILON,
) -> str:
    eligible = [
        skill for skill in _eligible_skills(ratings, webcam_enabled)
        if skill != "relevance" or relevance_available
    ]
    if not eligible:
        raise ValueError("No skills are available for this practice mode")
    if rng.random() < epsilon:
        return rng.choice(eligible)
    weakest = min(float(ratings[skill]) for skill in eligible)
    # A smooth decay favors weaker skills while letting nearby skills receive work.
    weights = [math.exp(-(float(ratings[skill]) - weakest) / 100.0) for skill in eligible]
    return rng.choices(eligible, weights=weights, k=1)[0]


def _recommend(user_state: Mapping[str, Any], mode: str, salt: str = "") -> dict[str, Any]:
    question_count_for_mode(mode)
    ratings = _initial_elo(user_state)
    webcam_enabled = bool(user_state.get("webcam_enabled", False))
    rng = _stable_rng(user_state, mode, salt)
    relevance_available = _relevance_available(user_state)
    skill = _choose_skill(
        ratings, webcam_enabled, rng, relevance_available=relevance_available,
    )
    difficulty_state = user_state.get("difficulty_by_skill", {})
    difficulty = (
        max(1, min(5, int(difficulty_state[skill])))
        if isinstance(difficulty_state, Mapping) and skill in difficulty_state
        else choose_difficulty(ratings[skill])
    )
    questions = _QUESTION_BANK[skill]
    question = questions[rng.randrange(len(questions))]
    return {
        "skill_ratings": {
            name: value for name, value in elo_to_skill_ratings(ratings).items()
            if (name != "relevance" or relevance_available)
            and (name != "eye_contact" or webcam_enabled)
        },
        "next_skill": skill,
        "next_difficulty": difficulty,
        "next_question_type": _QUESTION_TYPES[skill],
        "question_text": question,
        "reason": (
            f"Practice {skill.replace('_', ' ')} at difficulty {difficulty}; "
            f"the Elo estimate targets about {TARGET_SUCCESS:.0%} success."
        ),
    }


def adaptive_recommendation(user_state: Mapping[str, Any], mode: str) -> dict[str, Any]:
    """Return the requested adaptive-object shape, including public ratings."""
    recommendation = _recommend(_user_state_with_history(user_state), mode)
    return {
        "skill_ratings": recommendation["skill_ratings"],
        "next_skill": recommendation["next_skill"],
        "next_difficulty": recommendation["next_difficulty"],
        "next_question_type": recommendation["next_question_type"],
    }


def plan_drill(user_state: Mapping[str, Any], mode: str) -> list[dict[str, Any]]:
    """Create the 1/3/6 question practice plan while retaining B's single-item callable."""
    count = question_count_for_mode(mode)
    return [_recommend(user_state, mode, salt=str(index)) for index in range(count)]


def next_drill(user_state: dict, mode: str) -> dict[str, Any]:
    """Return one next drill using B's strict ``DrillDecision`` output shape.

    The backend contract is exactly next_skill, difficulty, question_text and
    reason. `plan_drill` returns the requested multi-question mode plan.
    """
    if not isinstance(user_state, dict):
        raise TypeError("user_state must be a dict")
    prepared_state = _user_state_with_history(user_state)
    rebuilt_from_ratings = bool(prepared_state.pop("_state_rebuilt_from_ratings_only", False))
    recommendation = _recommend(prepared_state, mode)
    planned_count = question_count_for_mode(mode)
    reason = recommendation["reason"] + f" The {mode} session is planned for {planned_count} question(s)."
    if rebuilt_from_ratings:
        reason += " State rebuilt from ratings only."
    return {
        "next_skill": recommendation["next_skill"],
        "difficulty": recommendation["next_difficulty"],
        "question_text": recommendation["question_text"],
        "reason": reason,
    }


__all__ = [
    "SKILLS", "START_RATING", "K_FACTOR", "EARLY_K_FACTOR", "LATE_K_FACTOR",
    "EARLY_ANSWER_COUNT", "TARGET_SUCCESS", "MODE_QUESTION_COUNTS",
    "question_count_for_mode", "expected_success", "choose_difficulty",
    "update_elo_ratings", "update_user_state", "state_from_history", "elo_to_skill_ratings", "adaptive_recommendation",
    "plan_drill", "next_drill",
]
