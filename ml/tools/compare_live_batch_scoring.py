"""Compare live WAV scoring with batch-feature inference on a random test sample."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd
from scipy.stats import pearsonr

# Running this file directly puts ml/tools on sys.path; add the monorepo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ml.features.audio_pipeline import _transcribe
from ml.features.scoring import score_fluency_prosody
from ml.tools.train_fluency_prosody import (
    EMBEDDING_PATH,
    EMBEDDING_INDEX_PATH,
    FEATURE_PATH,
    HAND_FEATURES,
    MODEL_DIR,
)
import joblib

ML_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ML_DIR / "results" / "models"
SEED = 762
SAMPLE_SIZE = 30


def run() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run live and CPU-only scoring, then compare live output to cached inference."""
    features = pd.read_csv(FEATURE_PATH)
    embeddings = np.load(EMBEDDING_PATH, mmap_mode="r")
    index = pd.read_csv(EMBEDDING_INDEX_PATH)
    if features["row_id"].astype(str).tolist() != index["row_id"].astype(str).tolist():
        raise ValueError("HuBERT embedding index does not align with the feature table")
    columns = [f"hubert_{i:03d}" for i in range(embeddings.shape[1])]
    batch = pd.concat([features.reset_index(drop=True),
                       pd.DataFrame(embeddings, columns=columns)], axis=1)
    test = batch.loc[batch["split"].astype(str).str.lower().eq("test")]
    if len(test) < SAMPLE_SIZE:
        raise ValueError(f"Expected at least {SAMPLE_SIZE} test clips, got {len(test)}")
    sample = test.sample(n=SAMPLE_SIZE, random_state=SEED)
    models: dict[str, object] = {}
    for target in ("fluency", "prosody"):
        saved = joblib.load(MODEL_DIR / f"{target}_best.joblib")
        models[target] = saved["estimator"]

    records: list[dict[str, object]] = []
    started_all = time.perf_counter()
    for row_number, (_, row) in enumerate(sample.iterrows(), start=1):
        wav_path = Path(str(row["audio_path"]))
        if not wav_path.is_file():
            raise FileNotFoundError(f"Sample WAV does not exist: {wav_path}")
        asr_started = time.perf_counter()
        _transcript, timed_words = _transcribe(wav_path, None)
        asr_seconds = time.perf_counter() - asr_started
        live_inputs = {"transcript_words": timed_words}
        with redirect_stdout(io.StringIO()):
            live = score_fluency_prosody(
                wav_path, live_inputs, use_embeddings=True, benchmark_cpu=False,
                apply_calibration=True,
            )
            cpu = score_fluency_prosody(wav_path, live_inputs, use_embeddings=False)
        batch_row = pd.DataFrame([row])
        item: dict[str, object] = {
            "row_id": row["row_id"], "audio_path": str(wav_path),
            "speaker_id": row["speaker_id"], "split": row["split"],
            "asr_time_sec": asr_seconds,
            "live_processing_time_sec": live["processing_time_sec"],
            "cpu_handcrafted_time_sec": cpu["processing_time_sec"],
            "cpu_handcrafted_score_fluency": cpu["fluency"],
            "cpu_handcrafted_score_prosody": cpu["prosody"],
            "true_fluency": float(row["score_fluency"]) * 10.0,
            "true_prosody": float(row["score_prosodic"]) * 10.0,
        }
        for feature in HAND_FEATURES:
            live_value = live["aggregate_features"].get(feature)
            batch_value = row.get(feature)
            item[f"live_feature_{feature}"] = live_value
            item[f"batch_feature_{feature}"] = batch_value
            item[f"feature_diff_{feature}"] = (
                float(live_value) - float(batch_value)
                if pd.notna(live_value) and pd.notna(batch_value) else np.nan
            )
        for target in ("fluency", "prosody"):
            batch_prediction = float(models[target].predict(batch_row)[0] * 10.0)
            item[f"live_{target}"] = float(live[target])
            item[f"live_raw_{target}"] = float(live[f"raw_{target}"])
            item[f"batch_{target}"] = batch_prediction
            item[f"abs_diff_{target}"] = abs(float(live[target]) - batch_prediction)
        records.append(item)
        print(f"Processed {row_number}/{SAMPLE_SIZE}: {wav_path.name}")

    details = pd.DataFrame(records)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    detail_path = OUTPUT_DIR / "live_vs_batch_30clip.csv"
    details.to_csv(detail_path, index=False)
    metric_rows: list[dict[str, object]] = []
    for target in ("fluency", "prosody"):
        live = details[f"live_{target}"].to_numpy(dtype=float)
        batch_predictions = details[f"batch_{target}"].to_numpy(dtype=float)
        correlation = float(pearsonr(live, batch_predictions).statistic)
        metric_rows.append({
            "target": target,
            "n_clips": len(details),
            "seed": SEED,
            "split": "official test",
            "mean_absolute_difference": float(np.mean(np.abs(live - batch_predictions))),
            "mean_signed_difference_live_minus_batch": float(np.mean(live - batch_predictions)),
            "pearson_r": correlation,
            "calibrated_test_mae": float(np.mean(np.abs(live - details[f"true_{target}"].to_numpy(dtype=float)))),
            "batch_test_mae": float(np.mean(np.abs(batch_predictions - details[f"true_{target}"].to_numpy(dtype=float)))),
            "mean_cpu_handcrafted_sec": float(details["cpu_handcrafted_time_sec"].mean()),
            "median_cpu_handcrafted_sec": float(details["cpu_handcrafted_time_sec"].median()),
        })
    summary = pd.DataFrame(metric_rows)
    summary_path = OUTPUT_DIR / "live_vs_batch_30clip_summary.csv"
    summary.to_csv(summary_path, index=False)
    feature_rows = []
    for feature in HAND_FEATURES:
        delta = pd.to_numeric(details[f"feature_diff_{feature}"], errors="coerce").dropna()
        feature_rows.append({
            "feature": feature,
            "mean_signed_difference_live_minus_batch": float(delta.mean()) if len(delta) else np.nan,
            "mean_absolute_difference": float(delta.abs().mean()) if len(delta) else np.nan,
            "clips_with_values": len(delta),
        })
    feature_summary = pd.DataFrame(feature_rows).sort_values("mean_absolute_difference", ascending=False)
    feature_path = OUTPUT_DIR / "live_batch_feature_differences_30clip.csv"
    feature_summary.to_csv(feature_path, index=False)
    total = time.perf_counter() - started_all
    print("\nLive WAV scores vs. cached batch-feature predictions:")
    print(summary.to_string(index=False, float_format=lambda value: f"{value:.4f}"))
    print("\nLargest handcrafted feature differences (live minus batch):")
    print(feature_summary.head(11).to_string(index=False, float_format=lambda value: f"{value:.4f}"))
    print(f"Mean CPU-only handcrafted call time: {details['cpu_handcrafted_time_sec'].mean():.3f} sec/clip")
    print(f"Median CPU-only handcrafted call time: {details['cpu_handcrafted_time_sec'].median():.3f} sec/clip")
    print(f"Total validation wall time (30 clips, both scoring modes): {total:.1f} sec")
    print(f"Per-clip results: {detail_path}")
    print(f"Summary: {summary_path}")
    print(f"Feature deltas: {feature_path}")
    return details, summary


if __name__ == "__main__":
    run()
