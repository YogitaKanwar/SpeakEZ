from typing import Annotated, Literal
import math

from pydantic import BaseModel, Field, model_validator
from content_feedback import ContentFeedback

PracticeMode = Literal["drill_5", "focus_15", "full_30"]


class ScoreRequest(BaseModel):
    session_id: str = Field(default="sample-session", min_length=1, max_length=100)
    answer_id: str = Field(default="sample-answer", min_length=1, max_length=100)
    mode: PracticeMode = "drill_5"
    question_text: str = Field(default="Tell me about yourself.", min_length=1, max_length=1500)
    target_skill: str = Field(default="self_introduction", min_length=1, max_length=80)
    difficulty: int = Field(default=2, ge=1, le=5)
    webcam_enabled: bool = False
    webcam_metrics: "Webcam | None" = None
    retry_of: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def current_camera_consent(self):
        if self.webcam_metrics and self.webcam_metrics.enabled != self.webcam_enabled:
            raise ValueError("Webcam metrics must match current-session camera consent")
        if self.webcam_metrics and not self.webcam_enabled and any(value is not None for value in self.webcam_metrics.model_dump(exclude={"enabled"}).values()):
            raise ValueError("Camera-off metrics must be null")
        if self.webcam_metrics and self.webcam_enabled:
            if any(getattr(self.webcam_metrics, key) is None for key in ("gaze_ratio", "head_pose_var", "away_events")):
                raise ValueError("Camera-on gaze aggregates must be complete")
            if (self.webcam_metrics.posture_score is None) != (self.webcam_metrics.slouch_events is None):
                raise ValueError("Posture score and events must be supplied together")
            if not math.isfinite(self.webcam_metrics.head_pose_var):
                raise ValueError("Head pose variance must be finite")
        return self


class AnswerRecord(BaseModel):
    session_id: str
    answer_id: str
    mode: PracticeMode
    question_text: str
    target_skill: str
    difficulty: int = Field(ge=1, le=5)
    duration_sec: float = Field(gt=0)


class TimedWord(BaseModel):
    word: str
    start: float = Field(ge=0)
    end: float = Field(gt=0)

    @model_validator(mode="after")
    def end_after_start(self):
        if self.end <= self.start:
            raise ValueError("word end must be after its start")
        return self


class TimedEvent(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)

    @model_validator(mode="after")
    def end_after_start(self):
        if self.end <= self.start:
            raise ValueError("event end must be after its start")
        return self


class FillerEvent(TimedEvent):
    word: str


class Speech(BaseModel):
    transcript: str
    words: list[TimedWord]
    filler_events: list[FillerEvent]
    pause_events: list[TimedEvent]


class AudioFeatures(BaseModel):
    wpm: float = Field(ge=0)
    speech_ratio: float = Field(ge=0, le=1)
    pause_ratio: float = Field(ge=0, le=1)
    avg_pause_sec: float = Field(ge=0)
    pitch_mean: float = Field(ge=0)
    pitch_std: float = Field(ge=0)
    energy_std: float = Field(ge=0, le=1)
    jitter: float = Field(ge=0, le=1)
    shimmer: float = Field(ge=0, le=1)
    filler_rate: float = Field(ge=0)
    repetition_rate: float = Field(ge=0)


class Webcam(BaseModel):
    enabled: bool
    gaze_ratio: float | None = Field(default=None, ge=0, le=1)
    head_pose_var: float | None = Field(default=None, ge=0)
    posture_score: float | None = Field(default=None, ge=0, le=1)
    away_events: list[TimedEvent] | None = None
    slouch_events: list[TimedEvent] | None = None


class Scores(BaseModel):
    fluency: float | None = Field(ge=0, le=100)
    prosody: float | None = Field(ge=0, le=100)
    disfluency: float | None = Field(ge=0, le=100)
    relevance: float | None = Field(ge=0, le=100)
    structure: float | None = Field(ge=0, le=100)
    delivery_overall: float | None = Field(ge=0, le=100)
    eye_contact: float | None = Field(default=None, ge=0, le=100)
    posture: float | None = Field(default=None, ge=0, le=100)
    vocal_assertiveness: float | None = Field(default=None, ge=0, le=100)
    vocal_energy: float | None = Field(default=None, ge=0, le=100)


class Explanation(BaseModel):
    feature: str
    direction: Literal["up", "down"]
    impact: float = Field(ge=0, le=1)
    text: str
    timestamp: float | None = Field(default=None, ge=0)


class Adaptive(BaseModel):
    skill_ratings: dict[str, Annotated[float, Field(ge=0, le=100)]]
    next_skill: str
    next_difficulty: int = Field(ge=1, le=5)
    next_question_type: str


class ScoreResponse(AnswerRecord, Speech):
    audio_features: AudioFeatures
    webcam: Webcam
    scores: Scores
    explanations: list[Explanation]
    flags: list[str]
    adaptive: Adaptive
    simulated: bool = Field(default=True, strict=True)
    relevance_basis: Literal["topic_match", "rubric"] = "topic_match"
    content_feedback: ContentFeedback | None = None

    @model_validator(mode="after")
    def validate_contract_consistency(self):
        if self.relevance_basis == "rubric" and (
            self.content_feedback is None or self.content_feedback.source != "llm_assessment"
            or self.content_feedback.relevance_rubric_score is None or self.scores.relevance is None
        ):
            raise ValueError("Rubric relevance requires an available score and validated LLM rubric feedback")
        timed_events = self.words + self.filler_events + self.pause_events
        if self.webcam.away_events:
            timed_events += self.webcam.away_events
        if self.webcam.slouch_events:
            timed_events += self.webcam.slouch_events
        if any(event.end > self.duration_sec for event in timed_events):
            raise ValueError("speech and webcam event timestamps must fit within duration_sec")
        if any(event.end - event.start <= 0.7 for event in self.pause_events):
            raise ValueError("pause events must be longer than 0.7 seconds")
        if any(
            explanation.timestamp is not None and explanation.timestamp > self.duration_sec
            for explanation in self.explanations
        ):
            raise ValueError("explanation timestamps must fit within duration_sec")
        if not self.webcam.enabled:
            webcam_metrics = self.webcam.model_dump(exclude={"enabled"})
            if any(value is not None for value in webcam_metrics.values()):
                raise ValueError("webcam metrics must be null when webcam is disabled")
            if self.scores.eye_contact is not None or self.scores.posture is not None:
                raise ValueError("camera-dependent scores must be null when webcam is disabled")
        else:
            if self.scores.eye_contact is None:
                raise ValueError("Eye contact score must be present when webcam is enabled")
            if (self.webcam.posture_score is None) != (self.scores.posture is None):
                raise ValueError("Posture score must match posture availability")
        return self


ScoreRequest.model_rebuild()
