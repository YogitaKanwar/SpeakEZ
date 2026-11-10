"""Small, lazy-on-disk loaders for prepared SpeakEZ datasets."""

from __future__ import annotations

import json
import re
import io
from pathlib import Path
import subprocess
import wave
import pandas as pd

DATA_DIR = Path(__file__).resolve().parent / "data"
_LEXICAL_FILLER = re.compile(r"\b(?:um+|uh+|er+|erm+|hmm+)\b", re.IGNORECASE)


def detect_lexical_fillers(transcript: str) -> list[str]:
    """SEP fallback: return lexical fillers found in an existing transcript."""
    return [match.group(0).lower() for match in _LEXICAL_FILLER.finditer(transcript)]


def _load(name: str, required: tuple[str, ...], fallback: str) -> pd.DataFrame:
    """Read one prepared CSV and validate its public loader schema."""
    path = DATA_DIR / name
    if not path.is_file():
        print(f"{name}: unavailable. Fallback: {fallback}")
        raise FileNotFoundError(f"Prepared dataset missing: {path}")
    frame = pd.read_csv(path)
    missing = set(required).difference(frame.columns)
    if missing:
        raise ValueError(f"{path.name} missing columns: {sorted(missing)}")
    _print_statistics(name, frame)
    return frame


def _print_statistics(name: str, frame: pd.DataFrame) -> None:
    """Print row count, duration and the dataset's useful label distribution."""
    if "duration_sec" in frame.columns:
        duration = pd.to_numeric(frame["duration_sec"], errors="coerce").fillna(0).sum()
    else:
        duration = 0.0
    print(f"{name}: {len(frame):,} rows; {duration / 3600:.2f} hours")

    if "speaker_l1" in frame.columns:
        distribution = frame["speaker_l1"].fillna("unknown").value_counts().to_dict()
        print(f"L1 distribution: {distribution}")
        if "subset" in frame.columns:
            print(f"Subset distribution: {frame['subset'].fillna('unknown').value_counts().to_dict()}")
        return

    distributions: dict[str, dict[str, int]] = {}
    for value in frame["labels"].dropna():
        try:
            labels = json.loads(value) if isinstance(value, str) else value
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(labels, dict):
            continue
        if "class" in labels:
            distributions.setdefault("class", {})[str(labels["class"])] = (
                distributions.setdefault("class", {}).get(str(labels["class"]), 0) + 1
            )
        else:
            for key in ("accuracy", "fluency", "prosodic", "total"):
                score = labels.get(key)
                if score is not None:
                    counts = distributions.setdefault(key, {})
                    counts[str(score)] = counts.get(str(score), 0) + 1
    if distributions:
        print(f"Label distribution: {distributions}")
    else:
        print("Label distribution: unavailable (labels contain transcripts only)")


def load_speechocean762() -> pd.DataFrame:
    """Load utterance scores, speaker demographics, and official split."""
    return _load(
        "speechocean762.csv",
        ("audio_path", "labels", "speaker_id", "split"),
        "download Speechocean762 with `python ml/tools/prepare_datasets.py speechocean762`.",
    )


def load_l2_arctic() -> pd.DataFrame:
    """Load local scripted and spontaneous Parquet rows with extracted WAV paths."""
    import pyarrow.parquet as pq

    source_dir = DATA_DIR / "l2arctic_hf" / "data"
    parquet_files = {
        "scripted": sorted(source_dir.glob("scripted-*.parquet")),
        "spontaneous": sorted(source_dir.glob("spontaneous-*.parquet")),
    }
    missing_subsets = [subset for subset, paths in parquet_files.items() if not paths]
    if missing_subsets:
        raise FileNotFoundError(
            f"L2-ARCTIC Parquet subset(s) missing under {source_dir}: {missing_subsets}. "
            "Fallback: check accents with your own recordings."
        )

    rows: list[dict[str, object]] = []
    for subset, paths in parquet_files.items():
        row_index = 0
        for parquet_path in paths:
            parquet = pq.ParquetFile(parquet_path)
            for batch in parquet.iter_batches(
                batch_size=32,
                columns=["audio", "ipa", "text", "g2p", "speaker_code", "speaker_gender", "speaker_native_language"],
                use_threads=False,
            ):
                for item in batch.to_pylist():
                    audio = item.get("audio") or {}
                    payload = audio.get("bytes")
                    if not payload:
                        row_index += 1
                        continue
                    speaker = str(item.get("speaker_code") or "unknown")
                    audio_path = DATA_DIR / "l2arctic_hf" / "audio" / subset / speaker / f"{row_index:05d}.wav"
                    duration = _write_audio(payload, audio_path)
                    transcript = {
                        "text": item.get("text"),
                        "ipa": item.get("ipa"),
                        "g2p": item.get("g2p"),
                    }
                    rows.append({
                        "audio_path": str(audio_path),
                        "labels": json.dumps(transcript, ensure_ascii=False),
                        "speaker_id": speaker,
                        "split": "unspecified",
                        "speaker_l1": item.get("speaker_native_language") or "unknown",
                        "subset": subset,
                        "speaker_gender": item.get("speaker_gender"),
                        "text": item.get("text"),
                        "ipa": item.get("ipa"),
                        "g2p": item.get("g2p"),
                        "duration_sec": duration,
                    })
                    row_index += 1
                del batch

    frame = pd.DataFrame.from_records(rows)
    if frame.empty:
        raise ValueError(f"No rows with embedded audio found under {source_dir}")
    _print_statistics("l2_arctic", frame)
    return frame


def _write_audio(payload: bytes, destination: Path) -> float:
    """Write an embedded WAV as 16 kHz mono, converting only when needed."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        try:
            with wave.open(str(destination), "rb") as audio:
                return audio.getnframes() / audio.getframerate()
        except (wave.Error, EOFError):
            pass

    try:
        with wave.open(io.BytesIO(payload), "rb") as source:
            rate, channels, width = source.getframerate(), source.getnchannels(), source.getsampwidth()
            frame_count = source.getnframes()
    except (wave.Error, EOFError) as exc:
        raise ValueError(f"Embedded audio is not a readable WAV for {destination}") from exc

    if rate == 16_000 and channels == 1 and width == 2:
        temporary = destination.with_suffix(".part")
        temporary.write_bytes(payload)
        temporary.replace(destination)
        return frame_count / rate

    temporary = destination.with_name(destination.stem + ".tmp.wav")
    subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", "pipe:0",
         "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(temporary)],
        input=payload,
        check=True,
    )
    temporary.replace(destination)
    with wave.open(str(destination), "rb") as output:
        return output.getnframes() / output.getframerate()


def load_sep28k() -> pd.DataFrame:
    """Load the prepared SEP-28k clip subset."""
    return _load(
        "sep28k_subset.csv",
        ("audio_path", "labels", "speaker_id", "split"),
        "use lexical filler detection only; do not call it stuttering-event detection.",
    )
