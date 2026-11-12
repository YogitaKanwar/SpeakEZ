"""Use Member A's rubric; keep provider transport on the backend."""
import sys
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from llm import call_json


class RubricResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    score: float = Field(ge=0, le=100)
    reason: str = Field(min_length=1, max_length=400, pattern=r"^[^\r\n]+$")


def rubric_llm(prompt: str, *, temperature: float = 0.0) -> dict:
    # The supplied prompt is authored by the shared rubric, not this adapter.
    result = call_json(prompt, {}, RubricResult, temperature=temperature)
    if result is None:
        raise ValueError("LLM rubric response is unavailable or invalid")
    return result.model_dump()


def assess_relevance(question: str, answer: str) -> RubricResult | None:
    if not question.strip() or not answer.strip():
        return None
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        from ml.features.rubric_relevance import rubric_relevance
        return RubricResult.model_validate(rubric_relevance(question, answer, llm=rubric_llm))
    except Exception:
        # Missing shared module/provider and invalid output leave topic matching
        # to relevance_score. Never replace the shared rubric with our own.
        return None
