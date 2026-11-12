"""Question-answer relevance scoring with an optional LLM rubric score."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ml.features.text_similarity import cosine_similarity

ML_DIR = Path(__file__).resolve().parents[1]
WEIGHTS_PATH = ML_DIR / "config" / "relevance_weights.json"


def _load_config() -> dict[str, Any]:
    with WEIGHTS_PATH.open("r", encoding="utf-8") as source:
        return json.load(source)


def relevance_score(
    question: str,
    answer: str,
    rubric_score: float | None = None,
) -> dict[str, Any]:
    """Score how directly an answer addresses a question on a 0–100 scale.

    With a rubric score, blend it with semantic similarity using configured
    weights. Without one, return a ``topic_match`` score and apply the data-fit
    off-topic cap when similarity is below its learned threshold.
    """
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be a non-empty string")
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("answer must be a non-empty string")
    if rubric_score is not None and not 0.0 <= float(rubric_score) <= 100.0:
        raise ValueError("rubric_score must be between 0 and 100")

    settings = _load_config()["relevance"]
    cosine = cosine_similarity(question, answer)
    base_similarity = min(100.0, max(0.0, cosine * 100.0))
    semantic_score = base_similarity
    if rubric_score is None:
        score = semantic_score
        score_type = "topic_match"
        threshold = settings.get("off_topic_similarity_threshold")
        cap = settings.get("off_topic_score_cap")
        if threshold is not None and cap is not None and base_similarity < float(threshold):
            score = min(score, float(cap))
            method = "topic similarity below the learned off-topic threshold"
        else:
            method = "sentence similarity"
    else:
        similarity_weight = max(0.0, float(settings["similarity_weight"]))
        rubric_weight = max(0.0, float(settings["rubric_weight"]))
        total_weight = similarity_weight + rubric_weight
        if total_weight <= 0:
            raise ValueError("Relevance weights must sum to a positive value")
        score = (similarity_weight * semantic_score + rubric_weight * float(rubric_score)) / total_weight
        score_type = "relevance"
        method = "sentence similarity and rubric"
    score = min(100.0, max(0.0, score))
    if score >= 70:
        reason = f"The answer is closely related to the question ({method})."
    elif score >= 40:
        reason = f"The answer is partly related to the question ({method})."
    else:
        reason = f"The answer has limited relevance to the question ({method})."
    return {
        "relevance_score": round(float(score), 2),
        "score_type": score_type,
        "topic_match": round(float(score), 2) if rubric_score is None else None,
        "reason": reason,
        "semantic_similarity": round(float(cosine), 4),
        "rubric_score": None if rubric_score is None else float(rubric_score),
    }


__all__ = ["relevance_score"]
