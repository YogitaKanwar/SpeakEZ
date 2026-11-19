"""Call SpeakEZ's real recording processor directly for local debugging.

This script does not start the API server or write any files. The backend's
``process_recording`` function creates and passes its normal ``assess_answer``
callback to the configured ML processor.
"""

from __future__ import annotations

import argparse
import sys
import traceback
import wave
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


SPEAKEZ_ROOT = Path(r"D:\SEM V\SpeakEZ")
BACKEND_ROOT = SPEAKEZ_ROOT / "backend"
ENV_CANDIDATES = (
    SPEAKEZ_ROOT / "backend.env",
    BACKEND_ROOT / ".env",
)

# Adapter warnings are appended to response.flags, including in worker mode.
ADAPTER_WARNING_CODES = {
    "contextual_filler",
    "repetition_inconsistent",
    "unclassified_time",
    "pause_average_mismatch",
    "low_pitch_review",
    "filler_rate_mismatch",
    "wpm_definition_review",
    "fixture_only",
}


def _load_backend_environment() -> Path:
    """Load the requested backend.env, falling back to backend/.env if present."""
    env_path = next((candidate for candidate in ENV_CANDIDATES if candidate.is_file()), None)
    if env_path is None:
        expected = " or ".join(str(path) for path in ENV_CANDIDATES)
        raise FileNotFoundError(f"Backend environment file not found: {expected}")
    # Match backend config's default dotenv behavior: existing process variables
    # win. Never display the parsed values because they can include credentials.
    load_dotenv(env_path, override=False)
    return env_path


def _wave_duration(path: Path) -> float:
    """Read the duration of a PCM WAV without loading its samples into memory."""
    with wave.open(str(path), "rb") as wav_file:
        rate = wav_file.getframerate()
        if rate <= 0:
            raise ValueError("WAV has an invalid sample rate")
        return wav_file.getnframes() / rate


def _print_exception_chain(error: BaseException) -> None:
    """Print tracebacks for the exception and every distinct cause/context."""
    visited: set[int] = set()

    def visit(current: BaseException, relation: str | None = None) -> None:
        if id(current) in visited:
            return
        visited.add(id(current))
        if relation:
            print(f"\n--- {relation}: {type(current).__name__}: {current} ---", file=sys.stderr)
        traceback.print_exception(
            type(current), current, current.__traceback__, chain=False, file=sys.stderr
        )
        if current.__cause__ is not None:
            visit(current.__cause__, "explicit cause")
        if current.__context__ is not None:
            visit(current.__context__, "implicit context")

    visit(error)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav_path", type=Path, help="Path to a PCM WAV recording")
    args = parser.parse_args()
    audio_path = args.wav_path.expanduser().resolve()
    if not audio_path.is_file():
        parser.error(f"WAV file does not exist: {audio_path}")

    try:
        _load_backend_environment()
        # Put both requested roots on the import path before importing backend
        # modules. The backend root contains ml.api; backend/ contains config,
        # schemas, ml_service and the rest of the API implementation.
        for import_root in (BACKEND_ROOT, SPEAKEZ_ROOT):
            root_text = str(import_root)
            if root_text not in sys.path:
                sys.path.insert(0, root_text)

        from ml_service import process_recording
        import ml_service
        from schemas import ScoreRequest

        duration_sec = _wave_duration(audio_path)
        request = ScoreRequest(
            session_id="debug-live-session",
            answer_id="debug-live-answer",
            mode="drill_5",
            question_text="Tell me about yourself.",
            target_skill="self_introduction",
            difficulty=2,
            webcam_enabled=False,
            webcam_metrics=None,
        )

        # In local mode, retain detailed AdapterReport warnings. In isolated
        # worker mode, process_recording returns their warning codes in flags.
        captured_warnings: list[dict[str, Any]] = []
        original_inspector = ml_service.inspect_audio_output

        def capture_warnings(raw: dict, **kwargs: Any):
            report = original_inspector(raw, **kwargs)
            captured_warnings.extend(
                issue.model_dump()
                for issue in report.issues
                if issue.severity == "warning"
            )
            return report

        ml_service.inspect_audio_output = capture_warnings
        response = process_recording(audio_path, duration_sec, request)
        response_dict = (
            response.model_dump()
            if hasattr(response, "model_dump")
            else dict(response)
        )
        print("result_top_level_keys:", sorted(response_dict.keys()))

        if captured_warnings:
            print("adapter_warnings:")
            for warning in captured_warnings:
                print(f"- {warning['path']}: {warning['message']}")
        else:
            flag_warnings = [
                flag for flag in response_dict.get("flags", [])
                if flag in ADAPTER_WARNING_CODES
            ]
            if flag_warnings:
                print("adapter_warning_codes:", sorted(set(flag_warnings)))
                print("(The backend worker returns warning codes, not issue messages.)")
            else:
                print("adapter_warnings: none")
        return 0
    except BaseException as error:
        _print_exception_chain(error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
