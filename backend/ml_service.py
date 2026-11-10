"""Lazy CPU-compatible callable boundary for Member A; no sample fallback in real mode."""

import importlib
import sys
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from fastapi import HTTPException

from config import COMPUTE_TYPE, DEVICE, ML_PROCESSOR
from ml_adapter import inspect_audio_output
from schemas import ScoreRequest, ScoreResponse


class AudioProcessor(Protocol):
    def __call__(self, audio_path: str, *, device: str, compute_type: str, metadata: dict) -> dict: ...


@lru_cache(maxsize=4)
def load_processor(specification: str) -> AudioProcessor:
    module_name, separator, function_name = specification.partition(":")
    if not separator or not module_name or not function_name.isidentifier():
        raise HTTPException(503, "ML_PROCESSOR must name an importable module:function.")
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        function = getattr(importlib.import_module(module_name), function_name)
    except Exception as error:
        raise HTTPException(503, "Member A's ML processor is unavailable. Install the actual module and its dependencies; sample JSON is not a model.") from error
    if not callable(function):
        raise HTTPException(503, "Configured ML processor is not callable.")
    return function


def process_recording(path: Path, duration_sec: float, request: ScoreRequest) -> ScoreResponse:
    processor = load_processor(ML_PROCESSOR)
    try:
        raw = processor(str(path), device=DEVICE, compute_type=COMPUTE_TYPE, metadata=request.model_dump())
    except Exception as error:
        raise HTTPException(503, "ML processing failed. Check Member A's callable signature and CPU dependencies; no mock result was substituted.") from error
    report = inspect_audio_output(raw, duration_sec=duration_sec, request=request)
    if report.response is None:
        raise HTTPException(503, detail={
            "message": "ML output is not ready for the frozen response contract. No scores or transcript were fabricated.",
            "issues": [issue.model_dump() for issue in report.issues], "unavailable": report.unavailable,
        })
    return report.response
