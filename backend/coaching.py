import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal, Protocol, cast

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

import database as db
from adaptive_history import load_skill_history
from interview import QuestionInput, bank_questions
from llm import call_json
from ml_service import load_processor
from mock_ml import score_answer
from schemas import PracticeMode, ScoreRequest


class DrillInput(BaseModel):
    mode: PracticeMode = "drill_5"
    source: Literal["auto", "simulated", "measured"] = "auto"


class DrillDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    next_skill: str = Field(min_length=1, max_length=80)
    difficulty: int = Field(ge=1, le=5)
    question_text: str = Field(min_length=5, max_length=1500)
    reason: str = Field(min_length=1, max_length=1000)


class AdaptiveProcessor(Protocol):
    def __call__(self, user_state: dict, mode: str) -> dict: ...


class ComparisonTip(BaseModel):
    tip: str = Field(min_length=1, max_length=600)


def rating_source(connection, user_id: str, requested: str = "auto") -> str:
    if requested != "auto":
        return requested
    measured = connection.scalar(select(db.SkillRating.skill).where(
        db.SkillRating.user_id == user_id, db.SkillRating.source == "measured").limit(1))
    return "measured" if measured is not None else "simulated"


def choose_drill(user_id: str, body: DrillInput):
    with db.connection() as connection:
        source = rating_source(connection, user_id, body.source)
        ratings = connection.scalars(select(db.SkillRating).where(db.SkillRating.user_id == user_id, db.SkillRating.source == source)).all()
        state = {"skill_ratings": {item.skill: item.rating for item in ratings}, "score_source": source,
                 "skill_history": load_skill_history(connection, user_id, source)}
    try:
        import config
        specification = os.getenv("ADAPTIVE_PROCESSOR", "ml.models.adaptive:next_drill")
        if config.ISOLATE_PROCESSING:
            from processing_worker import deadline, worker
            raw = worker.run("adaptive", {"specification": specification, "state": state, "mode": body.mode},
                             deadline("ADAPTIVE_TIMEOUT_SECONDS", 15))
        else:
            function = cast(AdaptiveProcessor, load_processor(specification))
            raw = function(state, body.mode)
        decision = DrillDecision.model_validate(raw)
        return {**decision.model_dump(), "source": "member_a_adaptive", "rating_source": source}
    except Exception:
        skill = min(ratings, key=lambda item: (item.rating, item.skill)).skill if ratings else "self_introduction"
        mapping = {"concise_delivery": "fluency", "evidence_and_impact": "structure", "topic_match": "relevance"}
        question = bank_questions(QuestionInput(count=1, difficulty=2, target_skill=mapping.get(skill, skill)))[0]
        return {"next_skill": skill, "difficulty": 2, "question_text": question.question_text,
                "source": "deterministic_fallback", "rating_source": source,
                "reason": f"Working on {skill.replace('_', ' ')}: lowest available {source} rating." if ratings else "No skill history yet; start with an introduction."}


def dashboard_summary(answers, ratings, demo=False):
    chronological = sorted(answers, key=lambda answer: answer.created_at)
    today = datetime.now(timezone.utc).date()
    days = {datetime.fromisoformat(answer.created_at).date() for answer in answers}
    cursor = today if today in days else today - timedelta(days=1)
    streak = 0
    while cursor in days:
        streak += 1; cursor -= timedelta(days=1)
    return {"streak": streak, "streak_timezone": "UTC", "demo_seconds": sum(answer.response["duration_sec"] for answer in answers if answer.origin == "sample"),
            "weakest_skills": [{"skill": item.skill, "rating": item.rating} for item in sorted(ratings, key=lambda item: (item.rating, item.skill))[:3]],
            "trends": [{"answer_id": answer.id, "created_at": answer.created_at, **answer.response["scores"],
                        "topic_match": answer.response["scores"]["relevance"] if answer.response.get("relevance_basis", "topic_match") == "topic_match" else None,
                        "rubric_relevance": answer.response["scores"]["relevance"] if answer.response.get("relevance_basis") == "rubric" else None}
                       for answer in chronological], "demo_view": demo}


router = APIRouter()


@router.get("/answers/{before_id}/compare/{after_id}")
def compare(before_id: str, after_id: str, x_user_id: str | None = Header(default=None)):
    from persistence import owned_session, owner
    user_id = owner(x_user_id)
    with db.connection() as connection:
        before, after = connection.get(db.Answer, before_id), connection.get(db.Answer, after_id)
        if not before or not after:
            raise HTTPException(404, "Comparison answer not found.")
        owned_session(connection, before.session_id, user_id); owned_session(connection, after.session_id, user_id)
        if before.response["question_text"] != after.response["question_text"]:
            raise HTTPException(422, "Compare answers to the same question.")
        deltas = {skill: round(after.response["scores"][skill] - value, 2) for skill, value in before.response["scores"].items() if value is not None and after.response["scores"].get(skill) is not None}
        before_basis = before.response.get("relevance_basis", "topic_match")
        after_basis = after.response.get("relevance_basis", "topic_match")
        if before_basis != after_basis:
            deltas.pop("relevance", None)
        simulated = before.response["simulated"] or after.response["simulated"]
        output = {"before_id": before_id, "after_id": after_id, "deltas": deltas,
                  "before_scores": before.response["scores"], "after_scores": after.response["scores"], "simulated": simulated,
                  "relevance_basis": after_basis, "relevance_comparable": before_basis == after_basis,
                  "tip": "These displayed scores are simulated; they cannot establish an improvement in your voice. Review the recordings and practise a clearer structure." if simulated else "Review the score differences alongside both recordings and their evidence.",
                  "tip_source": "deterministic_fallback"}
    generated = call_json("Describe only displayed numerical differences; simulation cannot prove actual speech improvement", {"deltas": deltas, "simulated": simulated}, ComparisonTip)
    if generated:
        output.update(tip=("Simulation only: " if simulated else "") + generated.tip, tip_source="llm")
    return output


@router.get("/answers/{answer_id}/comparison")
def linked_comparison(answer_id: str, x_user_id: str | None = Header(default=None)):
    from persistence import owner, owned_session
    user_id = owner(x_user_id)
    with db.connection() as connection:
        answer = connection.get(db.Answer, answer_id)
        if not answer:
            raise HTTPException(404, "Answer not found.")
        owned_session(connection, answer.session_id, user_id)
        link = connection.get(db.RetryLink, answer_id)
        if not link:
            return {"comparison": None}
        before_id = link.before_id
    return {"comparison": compare(before_id, answer_id, x_user_id)}


@router.post("/demo/seed")
def seed_demo(x_user_id: str | None = Header(default=None)):
    from persistence import owner
    user_id = owner(x_user_id)
    with db.connection() as connection:
        profile = connection.get(db.DemoProfile, user_id)
        if profile:
            return {"created": False, "sessions": 12, "notice": "Existing demonstration data preserved."}
        if connection.get(db.User, user_id) is None:
            connection.add(db.User(id=user_id)); connection.flush()
        demo_id = str(uuid.uuid4())
        connection.add(db.User(id=demo_id)); connection.flush()
        connection.add(db.DemoProfile(owner_id=user_id, demo_id=demo_id))
        for index in range(12):
            timestamp = (datetime.now(timezone.utc) - timedelta(days=11 - index)).isoformat()
            session_id, answer_id = str(uuid.uuid4()), str(uuid.uuid4())
            mode = ("drill_5", "focus_15", "full_30")[index % 3]
            response = score_answer(ScoreRequest(session_id=session_id, answer_id=answer_id, mode=mode, webcam_enabled=bool(index % 2)))
            response.flags += ["demo_sample", "seeded_demo"]
            for offset, skill in enumerate(("fluency", "prosody", "disfluency", "relevance", "structure", "delivery_overall")):
                setattr(response.scores, skill, min(98, 52 + index * 2.5 + offset))
            response.adaptive.skill_ratings = {"fluency": 52 + index * 2.5, "structure": 48 + index * 2.6, "relevance": 60 + index * 2}
            connection.add(db.PracticeSession(id=session_id, user_id=demo_id, mode=mode, camera_enabled=response.webcam.enabled, created_at=timestamp)); connection.flush()
            connection.add(db.Answer(id=answer_id, session_id=session_id, origin="sample", response=response.model_dump(), created_at=timestamp)); connection.flush()
            for skill, rating in response.adaptive.skill_ratings.items():
                connection.add(db.SkillHistory(answer_id=answer_id, skill=skill, user_id=demo_id, source="demo", rating=rating, created_at=timestamp))
                current = connection.get(db.SkillRating, (demo_id, skill, "demo"))
                if current:
                    current.rating, current.updated_at = rating, timestamp
                else:
                    connection.add(db.SkillRating(user_id=demo_id, skill=skill, source="demo", rating=rating, updated_at=timestamp))
            connection.flush()
        connection.commit()
    return {"created": True, "sessions": 12, "notice": "Seeded demonstration profile; separate from your recordings and ratings."}
