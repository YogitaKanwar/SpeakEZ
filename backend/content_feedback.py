"""Shared, validated feedback returned by the optional content assessor."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Check(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    present: bool
    evidence: str = Field(max_length=600)


class Structure(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    prep: list[Check]
    star: list[Check]
    score: float | None = Field(default=None, ge=0, le=100)
    reasons: list[str] = Field(default_factory=list, max_length=5)


class ContentFeedback(Structure):
    source: Literal["unavailable", "heuristic_checklist", "llm_assessment"]
    relevance_rubric_score: float | None = Field(default=None, ge=0, le=100)
    relevance_rubric_reason: str | None = Field(default=None, max_length=400)
