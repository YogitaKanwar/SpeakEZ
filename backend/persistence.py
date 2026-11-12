import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, UploadFile, File, Form
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

import database as db
from schemas import PracticeMode, ScoreRequest, ScoreResponse
from coaching import DrillInput, choose_drill, dashboard_summary, rating_source


class SessionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: PracticeMode = "drill_5"
    camera_enabled: bool = False


def owner(header: str | None) -> str:
    try:
        return str(uuid.UUID(header or ""))
    except ValueError as error:
        raise HTTPException(400, "A valid anonymous X-User-ID is required.") from error


def owned_session(connection, session_id: str, user_id: str, writable=False):
    record = connection.get(db.PracticeSession, session_id)
    if record is None:
        raise HTTPException(404, "Session not found.")
    if record.user_id != user_id:
        profile = connection.get(db.DemoProfile, user_id)
        if writable or not profile or profile.demo_id != record.user_id:
            raise HTTPException(404, "Session not found.")
    return record


def save_response(response: ScoreResponse, user_id: str, origin="recording", retry_of: str | None = None):
    with db.connection() as connection:
        owned_session(connection, response.session_id, user_id, writable=True)
        if retry_of:
            before = connection.get(db.Answer, retry_of)
            if not before:
                raise HTTPException(404, "Retry answer not found.")
            owned_session(connection, before.session_id, user_id)
            if any(before.response[key] != getattr(response, key) for key in ("question_text", "target_skill", "difficulty")):
                raise HTTPException(422, "A retry must preserve the question, skill and difficulty.")
        previous = connection.get(db.Answer, response.answer_id)
        if previous:
            if previous.session_id != response.session_id:
                raise HTTPException(409, "Answer identifier already belongs to another session.")
            return ScoreResponse.model_validate(previous.response)
        connection.add(db.Answer(id=response.answer_id, session_id=response.session_id,
                                 response=response.model_dump(), origin=origin))
        connection.flush()
        if retry_of:
            connection.add(db.RetryLink(after_id=response.answer_id, before_id=retry_of))
        source = "demo" if origin == "sample" else "simulated" if response.simulated else "measured"
        for skill, rating in response.adaptive.skill_ratings.items():
            if source == "measured" and skill == "relevance" and response.relevance_basis != "rubric":
                skill = "topic_match"
            existing = connection.get(db.SkillRating, (user_id, skill, source))
            if existing:
                existing.rating, existing.updated_at = rating, db.now()
            else:
                connection.add(db.SkillRating(user_id=user_id, skill=skill, source=source, rating=rating))
            connection.add(db.SkillHistory(answer_id=response.answer_id, skill=skill, user_id=user_id,
                                           source=source, rating=rating))
        try:
            connection.commit()
        except IntegrityError as error:
            connection.rollback()
            raise HTTPException(409, "Answer already submitted; refresh the session.") from error
    return response


def answer_json(answer):
    return {"id": answer.id, "session_id": answer.session_id, "origin": answer.origin,
            "created_at": answer.created_at, "response": answer.response}


def router_for(score_upload):
    router = APIRouter()

    @router.post("/sessions", status_code=201)
    def create_session(body: SessionInput, x_user_id: str | None = Header(default=None)):
        user_id = owner(x_user_id) if x_user_id else str(uuid.uuid4())
        with db.connection() as connection:
            if connection.get(db.User, user_id) is None:
                connection.add(db.User(id=user_id))
                connection.flush()
            record = db.PracticeSession(id=str(uuid.uuid4()), user_id=user_id, mode=body.mode, camera_enabled=body.camera_enabled)
            connection.add(record)
            connection.commit()
            return {"id": record.id, "user_id": user_id, "mode": record.mode,
                    "camera_enabled": record.camera_enabled, "created_at": record.created_at}

    @router.get("/sessions/{session_id}")
    def get_session(session_id: str, x_user_id: str | None = Header(default=None)):
        with db.connection() as connection:
            record = owned_session(connection, session_id, owner(x_user_id))
            answers = connection.scalars(select(db.Answer).where(db.Answer.session_id == record.id).order_by(db.Answer.created_at)).all()
            return {"id": record.id, "mode": record.mode, "camera_enabled": record.camera_enabled,
                    "created_at": record.created_at, "answers": [answer_json(answer) for answer in answers]}

    @router.post("/answers", response_model=ScoreResponse)
    def submit_answer(audio: Annotated[UploadFile, File()], metadata: Annotated[str, Form()],
                      x_user_id: str | None = Header(default=None)):
        try:
            user_id = owner(x_user_id)
            request = ScoreRequest.model_validate_json(metadata)
            with db.connection() as connection:
                owned_session(connection, request.session_id, user_id, writable=True)
            response = score_upload(audio, request)
            return save_response(response, user_id, retry_of=request.retry_of)
        except ValidationError as error:
            raise HTTPException(422, "Invalid recording metadata.") from error
        finally:
            audio.file.close()

    @router.get("/dashboard")
    def dashboard(camera: Literal["on", "off"] | None = None, include_demo: bool = False, demo: bool = False,
                  x_user_id: str | None = Header(default=None)):
        user_id = owner(x_user_id)
        with db.connection() as connection:
            profile = connection.get(db.DemoProfile, user_id) if demo else None
            target_id = profile.demo_id if profile else user_id if not demo else "missing-demo"
            query = select(db.Answer).join(db.PracticeSession).where(db.PracticeSession.user_id == target_id)
            if not include_demo and not demo:
                query = query.where(db.Answer.origin != "sample")
            answers = connection.scalars(query.order_by(db.Answer.created_at.desc())).all()
            if camera:
                answers = [answer for answer in answers if answer.response["webcam"]["enabled"] == (camera == "on")]
            source = "demo" if demo else rating_source(connection, target_id)
            ratings = connection.scalars(select(db.SkillRating).where(db.SkillRating.user_id == target_id, db.SkillRating.source == source)).all()
            return {"answers": [answer_json(answer) for answer in answers],
                    "sessions": len({answer.session_id for answer in answers}),
                    "practice_seconds": sum(answer.response["duration_sec"] for answer in answers if answer.origin == "recording"),
                    "skill_ratings": {rating.skill: rating.rating for rating in ratings}, "skill_source": source,
                    "demo_included": include_demo or demo, **dashboard_summary(answers, ratings, demo)}

    @router.post("/next-drill")
    def next_drill(body: DrillInput = DrillInput(), x_user_id: str | None = Header(default=None)):
        user_id = owner(x_user_id)
        return choose_drill(user_id, body)

    return router
