"""Delete only the requesting owner's records, including their separate demo."""

from fastapi import APIRouter, Header
from sqlalchemy import delete, select

import database as db
from persistence import owner

router = APIRouter()


@router.delete("/me/data")
def delete_my_data(x_user_id: str | None = Header(default=None)):
    user_id = owner(x_user_id)
    with db.connection() as connection:
        profile = connection.get(db.DemoProfile, user_id)
        user_ids = [user_id] + ([profile.demo_id] if profile else [])
        sessions = select(db.PracticeSession.id).where(db.PracticeSession.user_id.in_(user_ids))
        answers = select(db.Answer.id).where(db.Answer.session_id.in_(sessions))
        # Delete dependants before parents so existing foreign keys stay valid.
        connection.execute(delete(db.RetryLink).where(
            db.RetryLink.before_id.in_(answers) | db.RetryLink.after_id.in_(answers)), execution_options={"synchronize_session": False})
        connection.execute(delete(db.SkillHistory).where(db.SkillHistory.user_id.in_(user_ids)))
        connection.execute(delete(db.SkillRating).where(db.SkillRating.user_id.in_(user_ids)))
        connection.execute(delete(db.SavedResume).where(db.SavedResume.user_id.in_(user_ids)))
        connection.execute(delete(db.DemoProfile).where(db.DemoProfile.owner_id == user_id))
        connection.execute(delete(db.Answer).where(db.Answer.session_id.in_(sessions)), execution_options={"synchronize_session": False})
        connection.execute(delete(db.PracticeSession).where(db.PracticeSession.user_id.in_(user_ids)))
        connection.execute(delete(db.User).where(db.User.id.in_(user_ids)))
        connection.commit()
    return {"deleted": True, "scope": "current_anonymous_user_and_owned_demo"}
