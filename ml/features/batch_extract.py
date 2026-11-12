"""Chunked, resumable feature-table extraction for local training audio."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import pandas as pd
from tqdm import tqdm

from ml.data_loaders import load_l2_arctic, load_speechocean762
from ml.features.audio_pipeline import (
    _count_repetition_tokens,
    _count_text_fillers,
    _tokens_from_transcript,
    extract_from_transcript,
)

ML_DIR = Path(__file__).resolve().parents[1]
RESULTS_DIR = ML_DIR / "results" / "features"
DATASETS = ("speechocean762", "l2_arctic")
BASE_COLUMNS = [
    "row_id", "dataset", "clip_id", "audio_path", "speaker_id", "split",
    "transcript", "labels", "duration_sec", "speaking_time_sec",
    "transcript_word_count", "transcript_filler_count", "transcript_repetition_count",
]
FEATURE_COLUMNS = [
    "wpm", "speech_ratio", "pause_ratio", "avg_pause_sec", "pitch_mean",
    "pitch_std", "energy_std", "jitter", "shimmer", "filler_rate", "repetition_rate",
]


def _json_dict(value: Any) -> dict[str, Any]:
    """Convert the CSV labels field to a dictionary without failing a batch."""
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _source_frame(dataset: str) -> pd.DataFrame:
    """Load compact path/transcript metadata for a supported dataset."""
    if dataset == "speechocean762":
        frame = load_speechocean762()
        frame["transcript"] = frame["labels"].map(lambda value: _json_dict(value).get("text", ""))
        return frame
    if dataset == "l2_arctic":
        frame = load_l2_arctic()
        frame["transcript"] = frame["text"].fillna("")
        return frame
    raise ValueError(f"Unsupported dataset: {dataset}")


def _row_id(dataset: str, audio_path: str) -> str:
    """Build a stable cache key from the dataset name and local audio path."""
    return f"{dataset}:{Path(audio_path).resolve().as_posix()}"


def _feature_row(dataset: str, source: dict[str, Any]) -> dict[str, Any]:
    """Extract one clip's audio and stored-transcript features (without ASR)."""
    audio_path = str(source["audio_path"])
    transcript = str(source.get("transcript") or "")
    parts = extract_from_transcript(audio_path, transcript)
    duration_sec = _audio_duration(audio_path)
    tokens = _tokens_from_transcript(transcript)
    labels = source.get("labels", "")
    label_dict = _json_dict(labels)
    row: dict[str, Any] = {
        "row_id": _row_id(dataset, audio_path),
        "dataset": dataset,
        "clip_id": Path(audio_path).stem,
        "audio_path": audio_path,
        "speaker_id": source.get("speaker_id", ""),
        "split": source.get("split", "unspecified"),
        "transcript": transcript,
        "labels": labels if isinstance(labels, str) else json.dumps(labels, ensure_ascii=False),
        "duration_sec": duration_sec,
        "speaking_time_sec": parts["audio_features"]["speech_ratio"] * duration_sec,
        "transcript_word_count": len(tokens),
        "transcript_filler_count": _count_text_fillers(tokens),
        "transcript_repetition_count": _count_repetition_tokens(tokens),
    }
    if dataset == "speechocean762":
        for score_name in ("accuracy", "fluency", "prosodic", "total"):
            row[f"score_{score_name}"] = label_dict.get(score_name)
        row["speaker_age"] = source.get("speaker_age")
        row["speaker_gender"] = source.get("speaker_gender")
    else:
        row["speaker_l1"] = source.get("speaker_l1", "unknown")
        row["subset"] = source.get("subset", "")
        row["speaker_gender"] = source.get("speaker_gender", "")
    row.update(parts["audio_features"])
    return row


def _audio_duration(audio_path: str) -> float:
    """Read duration from the WAV header with no sample allocation."""
    import wave

    with wave.open(audio_path, "rb") as audio:
        return audio.getnframes() / audio.getframerate()


def _existing_ids(output_path: Path) -> set[str]:
    """Read only the cache key column from an existing output table."""
    if not output_path.is_file() or output_path.stat().st_size == 0:
        return set()
    return set(pd.read_csv(output_path, usecols=["row_id"])["row_id"].dropna().astype(str))


def _output_columns(dataset: str) -> list[str]:
    columns = list(BASE_COLUMNS)
    if dataset == "speechocean762":
        columns.extend(["score_accuracy", "score_fluency", "score_prosodic", "score_total", "speaker_age", "speaker_gender"])
    else:
        columns.extend(["speaker_l1", "subset", "speaker_gender"])
    return columns + FEATURE_COLUMNS


def extract_dataset(dataset: str, chunk_size: int = 32) -> Path:
    """Process a dataset in small chunks and append completed rows as a cache."""
    if dataset not in DATASETS:
        raise ValueError(f"Choose one of: {', '.join(DATASETS)}")
    frame = _source_frame(dataset)
    output_path = RESULTS_DIR / f"{dataset}_features.csv"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    completed = _existing_ids(output_path)
    records: list[dict[str, Any]] = []
    failures: list[tuple[str, str]] = []
    pending = [row for row in frame.to_dict(orient="records")
               if _row_id(dataset, str(row["audio_path"])) not in completed]
    started = time.perf_counter()

    progress = tqdm(pending, desc=f"{dataset} features", unit="clip")
    for source in progress:
        try:
            records.append(_feature_row(dataset, source))
        except Exception as exc:
            failures.append((str(source.get("audio_path", "")), str(exc)))
            tqdm.write(f"Skipping {source.get('audio_path')}: {exc}")
        if len(records) >= chunk_size:
            _append_rows(output_path, records, _output_columns(dataset))
            completed.update(row["row_id"] for row in records)
            records.clear()
    if records:
        _append_rows(output_path, records, _output_columns(dataset))
        completed.update(row["row_id"] for row in records)

    elapsed = time.perf_counter() - started
    print(
        f"{dataset}: {len(completed):,}/{len(frame):,} rows cached; "
        f"{len(failures)} failed; {elapsed:.2f}s elapsed; table={output_path}"
    )
    if failures:
        failure_path = output_path.with_suffix(".errors.csv")
        pd.DataFrame(failures, columns=["audio_path", "error"]).to_csv(failure_path, index=False)
        print(f"Failure details: {failure_path}")
    return output_path


def _append_rows(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    """Append a checkpoint to CSV so an interrupted run can resume."""
    has_header = path.is_file() and path.stat().st_size > 0
    pd.DataFrame.from_records(rows).reindex(columns=columns).to_csv(
        path, mode="a", header=not has_header, index=False,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datasets", nargs="+", choices=(*DATASETS, "sep28k"), default=list(DATASETS))
    parser.add_argument("--chunk-size", type=int, default=32)
    args = parser.parse_args()
    if args.chunk_size < 1:
        parser.error("--chunk-size must be at least 1")
    if "sep28k" in args.datasets:
        print("SEP-28k skipped by project instruction; use detect_lexical_fillers only.")
    for dataset in args.datasets:
        if dataset == "sep28k":
            continue
        extract_dataset(dataset, chunk_size=args.chunk_size)


if __name__ == "__main__":
    main()
