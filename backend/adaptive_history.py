"""Read observed per-target-skill performance without changing saved answers."""

import json
import math
from datetime import datetime, timezone

from sqlalchemy import Text, cast, select

import database as db


def numeric(value):
    """Accept legacy numeric strings, but never booleans, NaN or infinity."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        result = float(value)
    except (ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def history_row(response, created_at, source):
    # SQLite JSON columns can contain raw invalid JSON or a JSON-encoded string.
    # Bound decoding to the stored JSON plus one legacy string wrapper.
    for _ in range(2):
        if not isinstance(response, str):
            break
        try:
            response = json.loads(response)
        except (ValueError, RecursionError):
            return None
    if not isinstance(response, dict):
        return None
    simulated = response.get("simulated")
    if simulated is not None:
        if not isinstance(simulated, bool) or simulated != (source == "simulated"):
            return None

    skill = response.get("target_skill")
    scores = response.get("scores")
    if not isinstance(skill, str) or not skill.strip() or not isinstance(scores, dict):
        return None
    # The question bank calls delivery "delivery"; the frozen score contract
    # persists that same measurement as "delivery_overall".
    score = numeric(scores.get("delivery_overall" if skill == "delivery" else skill))
    difficulty = numeric(response.get("difficulty"))
    if score is None or not 0 <= score <= 100:
        return None
    if difficulty is None or not 1 <= difficulty <= 5 or not difficulty.is_integer():
        return None
    try:
        timestamp = datetime.fromisoformat(created_at)
        if timestamp.tzinfo is None:
            # Older naive timestamps were also written in UTC.
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        timestamp = timestamp.astimezone(timezone.utc).isoformat(timespec="microseconds")
    except (TypeError, ValueError, OverflowError):
        return None
    return {"skill": skill, "score": score, "difficulty": int(difficulty),
            "created_at": timestamp.replace("+00:00", "Z")}


def load_skill_history(connection, user_id: str, source: str) -> list[dict]:
    # Select response as TEXT so SQLAlchemy's JSON decoder cannot abort the
    # entire query when just one legacy record contains malformed JSON.
    query = (select(db.Answer.id, cast(db.Answer.response, Text), db.Answer.created_at)
             .join(db.PracticeSession, db.Answer.session_id == db.PracticeSession.id)
             .where(db.PracticeSession.user_id == user_id, db.Answer.origin != "sample")
             .order_by(db.Answer.created_at, db.Answer.id))
    history = []
    for answer_id, response, created_at in connection.execute(query):
        row = history_row(response, created_at, source)
        if row is not None:
            history.append((row, answer_id))
    # Normalize offsets before the final sort: lexical order of stored ISO
    # timestamps alone is insufficient for mixed offsets/legacy naive dates.
    history.sort(key=lambda item: (item[0]["created_at"], item[1]))
    return [row for row, _ in history]
