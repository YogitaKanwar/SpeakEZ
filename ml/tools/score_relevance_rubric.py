"""Score labeled relevance pairs with the LLM, resuming from a local CSV cache."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ml.features.rubric_relevance import rubric_relevance
from ml.features.llm_client import LLMConfigurationError, LLMRequestError

ML_DIR = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ML_DIR / "data" / "relevance_labels.csv"
DEFAULT_CACHE = ML_DIR / "results" / "relevance_rubric_cache.csv"


def _cache_key(question: str, answer: str) -> str:
    canonical = f"{question.strip()}\n---ANSWER---\n{answer.strip()}".encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _save_cache(path: Path, cache: dict[str, dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([
        {"cache_key": key, **value} for key, value in cache.items()
    ], columns=["cache_key", "question", "answer", "score", "reason"]).to_csv(path, index=False)


def score_file(input_path: Path = DEFAULT_INPUT, cache_path: Path = DEFAULT_CACHE,
               force: bool = False) -> pd.DataFrame:
    """Score each distinct pair, checkpoint results, and add rubric_score."""
    frame = pd.read_csv(input_path, keep_default_na=False)
    required = {"question", "answer", "label"}
    if not required.issubset(frame.columns):
        raise ValueError(f"Input must include columns: {', '.join(sorted(required))}")
    if len(frame) != 46:
        raise ValueError(f"Expected 46 labeled pairs, found {len(frame)}")

    cache: dict[str, dict[str, object]] = {}
    if cache_path.is_file() and not force:
        cached_frame = pd.read_csv(cache_path, keep_default_na=False)
        for row in cached_frame.to_dict(orient="records"):
            cache[str(row["cache_key"])] = {
                "question": row["question"], "answer": row["answer"],
                "score": float(row["score"]), "reason": str(row["reason"]),
            }

    scores: list[float] = []
    reasons: list[str] = []
    for number, row in enumerate(frame.to_dict(orient="records"), start=1):
        question, answer = str(row["question"]), str(row["answer"])
        key = _cache_key(question, answer)
        was_cached = not force and key in cache
        if was_cached:
            result = cache[key]
        else:
            result = rubric_relevance(question, answer)
            cache[key] = {
                "question": question, "answer": answer,
                "score": float(result["score"]), "reason": str(result["reason"]),
            }
            # Checkpoint after each new API result so an interrupted run resumes.
            _save_cache(cache_path, cache)
        scores.append(float(result["score"]))
        reasons.append(str(result["reason"]))
        print(f"Rubric scoring: {number}/46 ({'cache' if was_cached else 'LLM'})", flush=True)

    frame["rubric_score"] = scores
    # Reasons live in the cache, keeping the requested label table compact.
    temp_path = input_path.with_suffix(input_path.suffix + ".tmp")
    frame.to_csv(temp_path, index=False)
    temp_path.replace(input_path)
    print(f"Added rubric_score to {input_path}")
    print(f"Cached rubric responses: {cache_path}")
    return frame


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_csv", nargs="?", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--force", action="store_true", help="Ignore cached pair scores and call the LLM again")
    args = parser.parse_args()
    try:
        score_file(args.input_csv, args.cache, force=args.force)
    except (LLMConfigurationError, LLMRequestError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
