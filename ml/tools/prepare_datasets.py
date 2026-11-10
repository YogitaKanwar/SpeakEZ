"""Resumable dataset preparation for SpeakEZ. Run from any working directory."""

from __future__ import annotations

import argparse
import json
import io
from pathlib import Path
import shutil
import subprocess
import tarfile
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from typing import Any, Iterator

import pandas as pd
from urllib.parse import urlparse

ML_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ML_DIR / "data"
TARGET_RATE = 16_000
SPEECHOCEAN_URL = "https://www.openslr.org/resources/101/speechocean762.tar.gz"
APPLE_RAW = "https://raw.githubusercontent.com/apple-aiml-research/ml-stuttering-events-dataset/main"
SEP_EVENTS = {
    "Block": "block",
    "Prolongation": "prolongation",
    "SoundRep": "sound_repetition",
    "WordRep": "word_repetition",
    "Interjection": "interjection",
    "NoStutteredWords": "no_event",
}


def resumable_download(url: str, destination: Path) -> None:
    """Download to a .part file, continuing from existing bytes when supported."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(destination.suffix + ".part")
    offset = partial.stat().st_size if partial.exists() else 0
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    request = urllib.request.Request(url, headers=headers)
    try:
        response = urllib.request.urlopen(request, timeout=60)
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not download {url}: {exc}") from exc
    status = getattr(response, "status", 200)
    if offset and status != 206:
        offset = 0
    with response, partial.open("ab" if offset else "wb") as output:
        shutil.copyfileobj(response, output, length=1024 * 1024)
    partial.replace(destination)


def normalize_wav(source: Path, destination: Path, offset: float = 0.0, duration: float | None = None) -> float:
    """Convert one bounded audio region to 16 kHz mono WAV using ffmpeg."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size > 44:
        return duration or _probe_duration(destination)
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
    if offset:
        command += ["-ss", f"{offset:.6f}"]
    command += ["-i", str(source)]
    if duration is not None:
        command += ["-t", f"{duration:.6f}"]
    command += ["-vn", "-ac", "1", "-ar", str(TARGET_RATE), "-c:a", "pcm_s16le", str(destination)]
    subprocess.run(command, check=True)
    return _probe_duration(destination)


def _probe_duration(path: Path) -> float:
    """Read WAV duration without loading samples into RAM."""
    import wave

    with wave.open(str(path), "rb") as audio:
        return audio.getnframes() / audio.getframerate()


def _convert_audio_bytes(payload: bytes, destination: Path) -> float:
    """Convert one embedded Parquet audio payload without retaining a dataset in RAM."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists() or destination.stat().st_size <= 44:
        import wave

        with wave.open(io.BytesIO(payload), "rb") as source:
            already_normalized = (
                source.getframerate() == TARGET_RATE
                and source.getnchannels() == 1
                and source.getsampwidth() == 2
            )
            frames = source.getnframes()
        if already_normalized:
            temporary = destination.with_suffix(destination.suffix + ".part")
            temporary.write_bytes(payload)
            temporary.replace(destination)
        else:
            command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                       "-i", "pipe:0", "-vn", "-ac", "1", "-ar", str(TARGET_RATE),
                       "-c:a", "pcm_s16le", str(destination)]
            subprocess.run(command, input=payload, check=True)
            return _probe_duration(destination)
        return frames / TARGET_RATE
    return _probe_duration(destination)


def _find_files(root: Path, filename: str) -> Iterator[Path]:
    yield from root.rglob(filename)


def _speaker_maps(root: Path, split: str) -> tuple[dict[str, str], dict[str, str]]:
    age_path, gender_path = root / split / "spk2age", root / split / "spk2gender"
    def read_map(path: Path) -> dict[str, str]:
        if not path.exists():
            return {}
        return {parts[0]: " ".join(parts[1:]) for line in path.read_text(encoding="utf-8").splitlines()
                if (parts := line.split()) and len(parts) > 1}
    return read_map(age_path), read_map(gender_path)


def _score_records(value: Any, record_key: str = "") -> Iterator[dict[str, Any]]:
    """Yield score dictionaries recursively; both official JSON styles are seen."""
    if isinstance(value, dict):
        if any(key in value for key in ("accuracy", "utt_accuracy", "total", "utt_total")):
            yield {**value, "utt_name": value.get("utt_name", value.get("utt_id", record_key))}
        else:
            for key, nested in value.items():
                yield from _score_records(nested, str(key))
    elif isinstance(value, list):
        for nested in value:
            yield from _score_records(nested, record_key)


def prepare_speechocean() -> Path:
    """Fetch and prepare official train/test files and sentence level scores."""
    parquet_dir = DATA_DIR / "speechocean762" / "data"
    parquet_files = {
        split: sorted(parquet_dir.glob(f"{split}-*.parquet"))
        for split in ("train", "test")
    }
    if all(parquet_files.values()):
        return _prepare_speechocean_parquet(parquet_files)

    archive = DATA_DIR / "downloads" / "speechocean762.tar.gz"
    extracted = DATA_DIR / "source" / "speechocean762"
    marker = extracted / ".extracted"
    if not marker.exists():
        resumable_download(SPEECHOCEAN_URL, archive)
        extracted.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive, "r:gz") as bundle:
            bundle.extractall(extracted, filter="data")
        marker.touch()
    roots = [p for p in extracted.rglob("train") if (p / "text").exists()]
    if not roots:
        raise FileNotFoundError("Could not find official train/text under extracted corpus")
    corpus = roots[0].parent
    all_info_paths = {p.parent.name: p for p in _find_files(corpus, "all-info.json")}
    if not all_info_paths:
        raise FileNotFoundError("Corpus is missing all-info.json score annotations")

    rows: list[dict[str, Any]] = []
    for split in ("train", "test"):
        split_dir = corpus / split
        all_info = all_info_paths.get(split)
        if all_info is None:
            raise FileNotFoundError(f"Corpus is missing {split}/all-info.json")
        score_by_id = {
            str(score["utt_name"]): score
            for score in _score_records(json.loads(all_info.read_text(encoding="utf-8")))
            if score.get("utt_name")
        }
        ages, genders = _speaker_maps(corpus, split)
        utt2spk = {line.split()[0]: line.split()[1] for line in (split_dir / "utt2spk").read_text().splitlines() if len(line.split()) >= 2}
        texts = {line.split(maxsplit=1)[0]: line.split(maxsplit=1)[1] for line in (split_dir / "text").read_text().splitlines() if len(line.split(maxsplit=1)) == 2}
        wavs = {line.split(maxsplit=1)[0]: line.split(maxsplit=1)[1] for line in (split_dir / "wav.scp").read_text().splitlines() if len(line.split(maxsplit=1)) == 2}
        for utt_id, wav_ref in wavs.items():
            speaker = utt2spk.get(utt_id, "")
            source = Path(wav_ref)
            if not source.is_absolute():
                source = corpus / source
            target = DATA_DIR / "speechocean762" / "audio" / split / f"{utt_id}.wav"
            normalize_wav(source, target)
            score = score_by_id.get(utt_id, {})
            rows.append({
                "audio_path": str(target), "labels": json.dumps({
                    "accuracy": score.get("accuracy", score.get("utt_accuracy")),
                    "fluency": score.get("fluency", score.get("utt_fluency")),
                    "prosodic": score.get("prosodic", score.get("utt_prosodic")),
                    "total": score.get("total", score.get("utt_total")),
                    "text": texts.get(utt_id, ""),
                }), "speaker_id": speaker, "split": split,
                "speaker_age": ages.get(speaker), "speaker_gender": genders.get(speaker),
                "duration_sec": _probe_duration(target),
            })
    return _write_and_report("speechocean762.csv", rows, "labels")


def _prepare_speechocean_parquet(parquet_files: dict[str, list[Path]]) -> Path:
    """Convert a downloaded Hugging Face Parquet export in small row batches."""
    import pyarrow.parquet as pq

    rows: list[dict[str, Any]] = []
    for split, files in parquet_files.items():
        for parquet_path in files:
            parquet = pq.ParquetFile(parquet_path)
            # Keep only required columns and process a small group at a time.
            columns = ["speaker", "age", "gender", "text", "accuracy", "fluency",
                       "prosodic", "total", "audio"]
            for batch in parquet.iter_batches(batch_size=32, columns=columns, use_threads=False):
                for index, item in enumerate(batch.to_pylist()):
                    audio = item.get("audio") or {}
                    payload = audio.get("bytes")
                    if not payload:
                        continue
                    utterance = Path(audio.get("path") or f"{parquet_path.stem}_{index}.wav").stem
                    speaker = str(item.get("speaker", ""))
                    target = DATA_DIR / "speechocean762" / "audio" / split / f"{utterance}.wav"
                    duration = _convert_audio_bytes(payload, target)
                    labels = {key: item.get(key) for key in ("accuracy", "fluency", "prosodic", "total")}
                    labels["text"] = item.get("text", "")
                    rows.append({
                        "audio_path": str(target), "labels": json.dumps(labels),
                        "speaker_id": speaker, "split": split,
                        "speaker_age": item.get("age"), "speaker_gender": item.get("gender"),
                        "duration_sec": duration,
                    })
                del batch
    return _write_and_report("speechocean762.csv", rows, "labels")


def prepare_l2_arctic(archive_path: Path) -> Path:
    """Prepare L2-ARCTIC from a manually acquired archive (registration required)."""
    if not archive_path.is_file():
        raise FileNotFoundError(f"L2-ARCTIC archive not found: {archive_path}")
    target_root = DATA_DIR / "source" / "L2-ARCTIC"
    if archive_path.suffix.lower() == ".zip":
        target_root.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive_path) as archive:
            archive.extractall(target_root)
    else:
        raise ValueError("L2-ARCTIC input must be the ZIP archive obtained from the official access form")
    speakers = {"ABA": "Arabic", "SKA": "Arabic", "YBAA": "Arabic", "ZHAA": "Arabic",
                "BWC": "Mandarin", "LXC": "Mandarin", "NCC": "Mandarin", "TXHC": "Mandarin",
                "ASI": "Hindi", "RRBI": "Hindi", "SVBI": "Hindi", "TNI": "Hindi",
                "HJK": "Korean", "HKK": "Korean", "YDCK": "Korean", "YKWK": "Korean",
                "EBVS": "Spanish", "ERMS": "Spanish", "MBMPS": "Spanish", "NJS": "Spanish",
                "HQTV": "Vietnamese", "PNV": "Vietnamese", "THV": "Vietnamese", "TLV": "Vietnamese"}
    rows: list[dict[str, Any]] = []
    for speaker_dir in target_root.rglob("wav"):
        speaker = speaker_dir.parent.name.upper()
        if speaker not in speakers:
            continue
        transcript_root = speaker_dir.parent / "transcript"
        for audio in speaker_dir.glob("*.wav"):
            transcript = next(transcript_root.glob(audio.stem + "*.txt"), None) if transcript_root.exists() else None
            if transcript is None:
                continue
            out = DATA_DIR / "l2_arctic" / "audio" / speaker / f"{audio.stem}.wav"
            duration = normalize_wav(audio, out)
            rows.append({"audio_path": str(out), "labels": transcript.read_text(encoding="utf-8", errors="replace").strip(),
                         "speaker_id": speaker, "speaker_l1": speakers[speaker], "split": "accent_check",
                         "duration_sec": duration})
    if not rows:
        raise RuntimeError("No L2-ARCTIC wav/transcript pairs found in the supplied archive")
    return _write_and_report("l2_arctic.csv", rows, "speaker_l1")


def _download_csv(name: str, destination: Path) -> None:
    if not destination.exists():
        resumable_download(f"{APPLE_RAW}/{name}", destination)


def prepare_sep28k(limit: int = 3000, seed: int = 42) -> Path:
    """Select a deterministic near-balanced subset, then fetch/extract only its episodes."""
    source_dir = DATA_DIR / "source" / "sep28k_metadata"
    source_dir.mkdir(parents=True, exist_ok=True)
    labels_path, episodes_path = source_dir / "SEP-28k_labels.csv", source_dir / "SEP-28k_episodes.csv"
    _download_csv(labels_path.name, labels_path)
    _download_csv(episodes_path.name, episodes_path)
    labels = pd.read_csv(labels_path, skipinitialspace=True)
    episodes = pd.read_csv(episodes_path, header=None, names=["title", "episode", "url", "show", "EpId"], skipinitialspace=True)
    episodes["EpId"] = pd.to_numeric(episodes["EpId"], errors="coerce")
    labels["EpId"] = pd.to_numeric(labels["EpId"], errors="coerce")
    labels["ClipId"] = pd.to_numeric(labels["ClipId"], errors="coerce")
    label_columns = list(SEP_EVENTS)
    for column in label_columns:
        labels[column] = pd.to_numeric(labels[column], errors="coerce").fillna(0)
    # A clip is assigned to the strongest of the six requested annotations.
    def class_label(row: pd.Series) -> str:
        events = {name: int(row[col]) for col, name in SEP_EVENTS.items()}
        top = max(events, key=events.get)
        return top if events[top] >= 2 else ""
    labels["class_label"] = labels.apply(class_label, axis=1)
    labels = labels[labels["class_label"].ne("")]
    per_class = max(1, limit // len(SEP_EVENTS))
    sampled = (labels.groupby("class_label", group_keys=False).apply(
        lambda group: group.sample(n=min(len(group), per_class), random_state=seed)
    ))
    if len(sampled) < limit:
        remaining = labels.drop(index=sampled.index, errors="ignore")
        if len(remaining):
            sampled = pd.concat([sampled, remaining.sample(n=min(limit-len(sampled), len(remaining)), random_state=seed)])
    sampled = sampled.head(limit).reset_index(drop=True)
    episode_lookup = episodes.set_index("EpId").to_dict("index")
    audio_dir = DATA_DIR / "sep28k" / "audio"
    raw_dir = DATA_DIR / "sep28k" / "episodes"
    rows: list[dict[str, Any]] = []
    for item in sampled.to_dict("records"):
        episode = episode_lookup.get(item["EpId"])
        if not episode:
            continue
        show, ep_id, clip_id = str(item["Show"]), int(item["EpId"]), int(item["ClipId"])
        key = f"{show}_{ep_id}"
        suffix = Path(urlparse(episode["url"]).path).suffix or ".mp3"
        raw = raw_dir / f"{key}{suffix}"
        if not raw.exists():
            try:
                resumable_download(episode["url"], raw)
            except RuntimeError as exc:
                print(f"Skipping SEP-28k episode {key}: {exc}")
                continue
        # SEP timestamps are in 16 kHz sample units.
        start_sec = float(item["Start"]) / TARGET_RATE
        clip = audio_dir / f"{key}_{clip_id:04d}.wav"
        try:
            duration = normalize_wav(raw, clip, offset=start_sec, duration=3.0)
        except (subprocess.CalledProcessError, OSError) as exc:
            print(f"Skipping SEP-28k clip {key}_{clip_id}: {exc}")
            continue
        counts = {SEP_EVENTS[col]: int(item[col]) for col in SEP_EVENTS}
        rows.append({"audio_path": str(clip), "labels": json.dumps({"class": item["class_label"], "votes": counts}),
                     "speaker_id": show, "split": "train", "duration_sec": duration})
    if not rows:
        raise RuntimeError("SEP-28k produced no clips. Check ffmpeg and episode URL availability.")
    return _write_and_report("sep28k_subset.csv", rows, "labels")


def _write_and_report(filename: str, rows: list[dict[str, Any]], label_col: str) -> Path:
    """Write the resulting table and print concise counts, duration and labels."""
    path = DATA_DIR / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame.from_records(rows)
    frame.to_csv(path, index=False)
    classes: Counter[str] = Counter()
    for value in frame[label_col].dropna():
        try:
            parsed = json.loads(value)
            label = parsed.get("class", "transcript") if isinstance(parsed, dict) else "transcript"
        except (TypeError, json.JSONDecodeError):
            label = str(value)
        classes[label] += 1
    total_seconds = float(frame.get("duration_sec", pd.Series(dtype=float)).sum())
    print(f"{filename}: {len(frame):,} clips; {total_seconds / 3600:.2f} hours")
    if "speaker_l1" in frame:
        print(f"Label distribution (speaker L1): {frame['speaker_l1'].value_counts().to_dict()}")
    elif filename == "speechocean762.csv":
        distributions: dict[str, dict[str, int]] = {}
        for dimension in ("accuracy", "fluency", "prosodic", "total"):
            scores: Counter[str] = Counter()
            for value in frame[label_col].dropna():
                try:
                    item = json.loads(value).get(dimension)
                    if item is not None:
                        scores[str(item)] += 1
                except (TypeError, json.JSONDecodeError):
                    continue
            distributions[dimension] = dict(scores)
        print(f"Label distribution (scores): {distributions}")
    else:
        print(f"Label distribution: {dict(classes)}")
    citations = {
        "speechocean762.csv": (
            "CC BY 4.0 | Zhang et al., Interspeech 2021, "
            "speechocean762: An Open-Source Non-native English Speech Corpus For Pronunciation Assessment"
        ),
        "l2_arctic.csv": (
            "CC BY-NC 4.0 | Zhao et al., Interspeech 2018, "
            "L2-ARCTIC: A Non-native English Speech Corpus"
        ),
        "sep28k_subset.csv": (
            "CC BY-NC 4.0 dataset annotations; source podcast audio retains owner copyright | "
            "Lea et al., ICASSP 2021, SEP-28k: A Dataset for Stuttering Event Detection from Podcasts"
        ),
    }
    print(f"Licence and citation: {citations[filename]}")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="dataset", required=True)
    sub.add_parser("speechocean762", help="Download official train/test corpus")
    l2 = sub.add_parser("l2-arctic", help="Prepare ZIP downloaded after official access form")
    l2.add_argument("--archive", required=True, type=Path)
    sep = sub.add_parser("sep28k", help="Select and prepare SEP-28k clips")
    sep.add_argument("--limit", type=int, default=3000)
    sep.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.dataset == "speechocean762":
        prepare_speechocean()
    elif args.dataset == "l2-arctic":
        prepare_l2_arctic(args.archive)
    else:
        prepare_sep28k(args.limit, args.seed)


if __name__ == "__main__":
    main()
