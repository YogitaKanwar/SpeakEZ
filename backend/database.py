"""Additive SQLite storage. Startup creates missing tables, never resets user data."""
import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import JSON, Boolean, Float, ForeignKey, String, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[str] = mapped_column(default=now)


class PracticeSession(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    mode: Mapped[str] = mapped_column(String)
    camera_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(default=now)


class Answer(Base):
    __tablename__ = "answers"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id"), index=True)
    origin: Mapped[str] = mapped_column(String, default="recording")
    response: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(default=now)


class SkillRating(Base):
    __tablename__ = "skill_ratings"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    skill: Mapped[str] = mapped_column(String, primary_key=True)
    source: Mapped[str] = mapped_column(String, primary_key=True)
    rating: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[str] = mapped_column(default=now)


class SkillHistory(Base):
    __tablename__ = "skill_history"
    answer_id: Mapped[str] = mapped_column(ForeignKey("answers.id"), primary_key=True)
    skill: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    source: Mapped[str] = mapped_column(String)
    rating: Mapped[float] = mapped_column(Float)
    created_at: Mapped[str] = mapped_column(default=now)


class SavedResume(Base):
    __tablename__ = "saved_resumes"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    resume_text: Mapped[str] = mapped_column(String)
    job_text: Mapped[str] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(default=now)


class RetryLink(Base):
    __tablename__ = "retry_links"
    after_id: Mapped[str] = mapped_column(ForeignKey("answers.id"), primary_key=True)
    before_id: Mapped[str] = mapped_column(ForeignKey("answers.id"), index=True)


class DemoProfile(Base):
    __tablename__ = "demo_profiles"
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    demo_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True)


DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{Path(__file__).with_name('speakez.db').as_posix()}")
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False, "timeout": 15})


@event.listens_for(engine, "connect")
def configure_sqlite(connection, record):
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=15000")


def init_db():
    Base.metadata.create_all(engine)


def connection():
    return sessionmaker(bind=engine, expire_on_commit=False)()
