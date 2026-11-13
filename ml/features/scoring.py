"""Inference for trained SpeakEZ fluency and prosody regressors."""

from __future__ import annotations

from pathlib import Path
import time
from typing import Any

import joblib
import librosa
import numpy as np
import pandas as pd
import torch
from transformers import HubertModel, Wav2Vec2FeatureExtractor

from ml.features.audio_pipeline import (
    _acoustic_features,
    _build_pause_events,
    _clip_words_to_speech,
    _count_repetitions,
    _find_fillers,
    _normalize_speech_segments,
    _transcribe,
    _vad_segments,
)

ML_DIR = Path(__file__).resolve().parents[1]
MODEL_DIR = ML_DIR / "models"
CALIBRATION_PATH = MODEL_DIR / "fluency_prosody_calibration.json"
HUBERT_ID = "facebook/hubert-base-ls960"
HAND_FEATURES = [
    "wpm", "speech_ratio", "pause_ratio", "avg_pause_sec", "pitch_mean",
    "pitch_std", "energy_std", "jitter", "shimmer", "filler_rate", "repetition_rate",
]
_extractor: Any = None
_model: Any = None
_estimators: dict[str, dict[str, Any]] = {}


def load_scoring_models() -> tuple[Any, Any, dict[str, Any]]:
    """Load shared HuBERT and regression models once for live inference."""
    global _estimators
    extractor, model = _load_hubert()
    if "embeddings" not in _estimators:
        loaded: dict[str, Any] = {}
        for target in ("fluency", "prosody"):
            path = MODEL_DIR / f"{target}_best.joblib"
            if not path.is_file():
                raise FileNotFoundError(f"Trained model missing: {path}")
            saved = joblib.load(path)
            estimator = saved.get("estimator") if isinstance(saved, dict) else saved
            if estimator is None:
                raise ValueError(f"Saved {target} winner has no inference estimator.")
            loaded[target] = estimator
        _estimators["embeddings"] = loaded
    return extractor, model, _estimators["embeddings"]


def _load_hubert() -> tuple[Any, Any]:
    global _extractor, _model
    if _extractor is None:
        _extractor = Wav2Vec2FeatureExtractor.from_pretrained(HUBERT_ID)
        _model = HubertModel.from_pretrained(HUBERT_ID, output_hidden_states=True).eval()
    return _extractor, _model


def _embed(audio: np.ndarray, extractor: Any, model: Any, device: str) -> tuple[np.ndarray, float]:
    """Time a single forward pass and return the mean of the final four layers."""
    model.to(device)
    features = extractor(audio, sampling_rate=16_000, return_tensors="pt")
    features = {key: value.to(device) for key, value in features.items()}
    if device == "cuda":
        torch.cuda.synchronize()
    start = time.perf_counter()
    with torch.inference_mode():
        output = model(**features, output_hidden_states=True)
        last_four = torch.stack(output.hidden_states[-4:], dim=0).mean(dim=0)
        vector = last_four.mean(dim=1).squeeze(0).float().cpu().numpy()
    if device == "cuda":
        torch.cuda.synchronize()
    elapsed = time.perf_counter() - start
    del features, output, last_four
    return vector, elapsed


def _embed_batch(
    clips: list[np.ndarray], extractor: Any, model: Any, device: str,
) -> tuple[list[np.ndarray], float]:
    """Embed every VAD window together in one padded HuBERT forward pass."""
    if not clips:
        return [], 0.0
    model.to(device)
    features = extractor(
        clips, sampling_rate=16_000, padding=True, return_attention_mask=True,
        return_tensors="pt",
    )
    features = {key: value.to(device) for key, value in features.items()}
    if device == "cuda":
        torch.cuda.synchronize()
    started = time.perf_counter()
    with torch.inference_mode():
        output = model(**features, output_hidden_states=True)
        hidden = torch.stack(output.hidden_states[-4:], dim=0).mean(dim=0)
        input_mask = features.get("attention_mask")
        if input_mask is None:
            input_mask = torch.ones_like(features["input_values"], dtype=torch.long)
        frame_mask = model._get_feature_vector_attention_mask(hidden.shape[1], input_mask)
        mask = frame_mask.unsqueeze(-1).to(hidden.dtype)
        vectors = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp_min(1.0)
        result = vectors.float().cpu().numpy().copy()
    if device == "cuda":
        torch.cuda.synchronize()
    elapsed = time.perf_counter() - started
    del features, output, hidden, mask, vectors
    return [row.copy() for row in result], elapsed


def _make_segments(regions: list[tuple[float, float]], duration: float) -> list[tuple[float, float]]:
    """Pack nearby VAD regions into 5–10 second windows; split long regions."""
    minimum, maximum, target = 5.0, 10.0, 7.5
    segments: list[tuple[float, float]] = []
    pending: list[tuple[float, float]] = []
    for start, end in regions:
        length = end - start
        if length > maximum:
            if pending:
                segments.append((pending[0][0], pending[-1][1]))
                pending.clear()
            count = int(np.ceil(length / target))
            step = length / count
            segments.extend((start + i * step, min(end, start + (i + 1) * step))
                            for i in range(count))
            continue
        # Keep long silences between speech regions out of the model window.
        if pending and (start - pending[-1][1] > 1.5 or end - pending[0][0] > maximum):
            segments.append((pending[0][0], pending[-1][1]))
            pending.clear()
        pending.append((start, end))
        if pending[-1][1] - pending[0][0] >= target:
            segments.append((pending[0][0], pending[-1][1]))
            pending.clear()
    if pending:
        tail = (pending[0][0], pending[-1][1])
        if segments and tail[1] - tail[0] < minimum and tail[1] - segments[-1][0] <= maximum:
            segments[-1] = (segments[-1][0], tail[1])
        else:
            segments.append(tail)
    if not segments and duration > 0:
        segments = [(0.0, duration)]
    return [(max(0.0, start), min(duration, end)) for start, end in segments if end > start]


def _segment_features(
    audio: np.ndarray,
    boundaries: tuple[float, float],
    regions: list[tuple[float, float]],
    all_words: list[dict[str, Any]],
) -> tuple[dict[str, float | None], float]:
    """Recreate batch-training features for one time window."""
    start, end = boundaries
    duration = end - start
    local_regions = [(max(a, start) - start, min(b, end) - start)
                     for a, b in regions if b > start and a < end]
    local_regions = _normalize_speech_segments(local_regions, duration)
    local_words = [
        {"word": str(word["word"]), "start": max(0.0, float(word["start"]) - start),
         "end": min(duration, float(word["end"]) - start)}
        for word in all_words if float(word["end"]) > start and float(word["start"]) < end
    ]
    pauses = _build_pause_events(local_regions, local_words, duration)
    local_words = _clip_words_to_speech(local_words, local_regions, pauses, duration)
    speech_duration = min(sum(b - a for a, b in local_regions), duration)
    filler_events = _find_fillers(local_words)
    acoustic = _acoustic_features(audio[int(start * 16_000):int(end * 16_000)])
    pause_duration = sum(item["end"] - item["start"] for item in pauses)
    features: dict[str, float | None] = {
        "wpm": len(local_words) / speech_duration * 60.0 if speech_duration > 0 else 0.0,
        "speech_ratio": speech_duration / duration if duration > 0 else 0.0,
        "pause_ratio": min(1.0, pause_duration / duration) if duration > 0 else 0.0,
        "avg_pause_sec": pause_duration / len(pauses) if pauses else 0.0,
        "pitch_mean": acoustic["pitch_mean"],
        "pitch_std": acoustic["pitch_std"],
        "energy_std": float(acoustic["energy_std"] or 0.0),
        "jitter": acoustic["jitter"],
        "shimmer": acoustic["shimmer"],
        "filler_rate": len(filler_events) / duration * 60.0 if duration > 0 else 0.0,
        "repetition_rate": _count_repetitions(local_words) / duration * 60.0 if duration > 0 else 0.0,
    }
    return features, max(speech_duration, duration)


def score_fluency_prosody(
    wav_path: str | Path,
    audio_features: dict[str, Any],
    use_embeddings: bool = True,
    benchmark_cpu: bool = True,
    apply_calibration: bool = True,
    device: str | None = None,
    cached_audio: np.ndarray | None = None,
    cached_vad_segments: list[tuple[float, float]] | None = None,
    stage_timings: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Score VAD-bounded 5–10s windows and return duration-weighted 0–100 scores.

    Optional ``audio_features['transcript_words']`` supplies the timed words from
    the audio contract and skips a second ASR pass. Otherwise this function
    transcribes once. Acoustic, pause, pace, filler and repetition features are
    recomputed per segment, matching the training extractor.
    """
    path = Path(wav_path)
    if not path.is_file():
        raise FileNotFoundError(f"Audio file not found: {path}")
    if not isinstance(audio_features, dict):
        raise TypeError("audio_features must be a mapping of handcrafted feature names to values")
    total_started = time.perf_counter()
    audio = (np.asarray(cached_audio, dtype=np.float32) if cached_audio is not None
             else librosa.load(path, sr=16_000, mono=True, dtype=np.float32)[0])
    if audio.size == 0:
        raise ValueError(f"Audio file is empty: {path}")

    duration = len(audio) / 16_000
    regions = (_normalize_speech_segments(cached_vad_segments, duration)
               if cached_vad_segments is not None
               else _normalize_speech_segments(_vad_segments(audio), duration))
    if not regions:
        raise ValueError("Silero VAD found no speech in the input WAV")
    words = audio_features.get("transcript_words")
    if words is None:
        _transcript, words = _transcribe(path, None)
    boundaries = _make_segments(regions, duration)

    extractor = hubert = None
    if device not in (None, "cpu", "cuda"):
        raise ValueError("device must be 'cpu', 'cuda', or None")
    use_gpu = bool(
        use_embeddings and torch.cuda.is_available()
        and (device in (None, "cuda"))
    )
    device = "cuda" if use_gpu else "cpu"
    if use_embeddings:
        extractor, hubert, estimators = load_scoring_models()
    else:
        estimators = {}
    if use_gpu and benchmark_cpu:
        cpu_total: float | None = 0.0
        for window in boundaries:
            start_sample, end_sample = int(window[0] * 16_000), int(window[1] * 16_000)
            _vector, elapsed = _embed(audio[start_sample:end_sample], extractor, hubert, "cpu")
            cpu_total += elapsed
    gpu_total = 0.0
    if not use_gpu and use_embeddings:
        cpu_total = 0.0
    elif use_gpu and not benchmark_cpu:
        cpu_total = None
    if not use_embeddings:
        # CPU-only inference has its own compact Ridge pipelines.
        if "handcrafted" not in _estimators:
            loaded = {}
            for target in ("fluency", "prosody"):
                saved = joblib.load(MODEL_DIR / f"{target}_handcrafted_ridge.joblib")
                loaded[target] = saved.get("estimator") if isinstance(saved, dict) else saved
            _estimators["handcrafted"] = loaded
        estimators = _estimators["handcrafted"]
    segment_rows: list[dict[str, Any]] = []
    weighted: dict[str, list[tuple[float, float]]] = {"fluency": [], "prosody": []}
    raw_weighted: dict[str, list[tuple[float, float]]] = {"fluency": [], "prosody": []}
    calibration: dict[str, dict[str, float]] = {}
    if use_embeddings and apply_calibration and CALIBRATION_PATH.is_file():
        import json
        calibration = json.loads(CALIBRATION_PATH.read_text(encoding="utf-8")).get("targets", {})
    acoustic_started = time.perf_counter()
    prepared: list[dict[str, Any]] = []
    clips: list[np.ndarray] = []
    for start, end in boundaries:
        start_sample, end_sample = int(start * 16_000), int(end * 16_000)
        clip = audio[start_sample:end_sample]
        features, weight = _segment_features(audio, (start, end), regions, words)
        row = {key: (np.nan if features[key] is None else float(features[key]))
               for key in HAND_FEATURES}
        prepared.append({"start": start, "end": end, "features": features, "weight": weight, "row": row})
        clips.append(clip)
    if stage_timings is not None:
        stage_timings["acoustic_features_sec"] = stage_timings.get("acoustic_features_sec", 0.0) + (time.perf_counter() - acoustic_started)

    if use_embeddings:
        assert extractor is not None and hubert is not None
        embeddings, embed_elapsed = _embed_batch(clips, extractor, hubert, device)
        if use_gpu:
            gpu_total += embed_elapsed
        else:
            cpu_total += embed_elapsed
        if stage_timings is not None:
            stage_timings["hubert_embedding_all_windows_sec"] = embed_elapsed
        for item, embedding in zip(prepared, embeddings):
            item["row"].update({f"hubert_{index:03d}": float(value) for index, value in enumerate(embedding)})

    score_started = time.perf_counter()
    frame = pd.DataFrame([item["row"] for item in prepared])
    raw_predictions = {
        target: np.clip(estimators[target].predict(frame) * 10.0, 0.0, 100.0)
        for target in ("fluency", "prosody")
    }
    if stage_timings is not None:
        stage_timings["scoring_sec"] = time.perf_counter() - score_started

    for position, item in enumerate(prepared):
        start, end = item["start"], item["end"]
        features, weight = item["features"], item["weight"]
        segment_scores: dict[str, float] = {}
        raw_scores: dict[str, float] = {}
        for target in ("fluency", "prosody"):
            raw_score = float(raw_predictions[target][position])
            raw_scores[target] = raw_score
            params = calibration.get(target) if use_embeddings and apply_calibration else None
            score = raw_score
            if params:
                score = float(np.clip(params["slope"] * raw_score + params["intercept"], 0.0, 100.0))
            segment_scores[target] = score
            raw_weighted[target].append((raw_score, weight))
            weighted[target].append((score, weight))
        segment_rows.append({"start": round(start, 3), "end": round(end, 3),
                             "duration_sec": round(end - start, 3), **segment_scores,
                             "raw_scores": raw_scores,
                             "features": {name: (None if value is None else float(value))
                                          for name, value in features.items()}})

    if use_embeddings and use_gpu:
        print(f"HuBERT embedding time (GPU, all segments): {gpu_total:.3f} sec")
        if cpu_total is None:
            print("HuBERT embedding time (CPU, all segments): skipped")
        else:
            print(f"HuBERT embedding time (CPU, all segments): {cpu_total:.3f} sec")
    elif use_embeddings:
        print("HuBERT embedding time (GPU, all segments): unavailable (CUDA not available)")
        print(f"HuBERT embedding time (CPU, all segments): {cpu_total:.3f} sec")
    else:
        print("HuBERT embedding skipped (use_embeddings=False)")
    final = {
        target: float(np.average([score for score, _weight in values],
                                 weights=[weight for _score, weight in values]))
        for target, values in weighted.items()
    }
    raw_final = {
        target: float(np.average([score for score, _weight in values],
                                 weights=[weight for _score, weight in values]))
        for target, values in raw_weighted.items()
    }
    aggregate_features: dict[str, float | None] = {}
    for feature in HAND_FEATURES:
        values = [(segment["features"][feature], segment["duration_sec"])
                  for segment in segment_rows if segment["features"][feature] is not None]
        finite = [(float(value), float(weight)) for value, weight in values if np.isfinite(value)]
        aggregate_features[feature] = (
            float(np.average([value for value, _weight in finite],
                             weights=[weight for _value, weight in finite]))
            if finite else None
        )
    elapsed_total = time.perf_counter() - total_started
    print(f"Score processing time ({'HuBERT + handcrafted' if use_embeddings else 'handcrafted Ridge'}): {elapsed_total:.3f} sec")
    return {
        **final,
        "raw_fluency": raw_final["fluency"],
        "raw_prosody": raw_final["prosody"],
        "segments": segment_rows,
        "aggregate_features": aggregate_features,
        "embedding_device": device if use_embeddings else None,
        "use_embeddings": use_embeddings,
        "calibrated": bool(calibration),
        "processing_time_sec": elapsed_total,
    }


__all__ = ["score_fluency_prosody"]
