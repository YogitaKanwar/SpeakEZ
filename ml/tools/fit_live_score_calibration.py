"""Fit score calibration on live WAV inference from official training clips."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ml.features.audio_pipeline import _transcribe
from ml.features.scoring import MODEL_DIR, score_fluency_prosody
from ml.tools.train_fluency_prosody import FEATURE_PATH

SAMPLE_SIZE = 300
SEED = 20261111


def run() -> dict[str, object]:
    """Score train WAVs on GPU, fit affine calibration, and save coefficients."""
    if not torch.cuda.is_available():
        raise RuntimeError("Calibration run requested on GPU, but CUDA is unavailable")
    table = pd.read_csv(FEATURE_PATH)
    train = table.loc[table["split"].astype(str).str.lower().eq("train")]
    sample = train.sample(n=SAMPLE_SIZE, random_state=SEED)
    records: list[dict[str, object]] = []
    started_all = time.perf_counter()
    for number, (_, row) in enumerate(sample.iterrows(), start=1):
        wav_path = Path(str(row["audio_path"]))
        if not wav_path.is_file():
            raise FileNotFoundError(f"Training WAV does not exist: {wav_path}")
        _transcript, timed_words = _transcribe(wav_path, None)
        with redirect_stdout(io.StringIO()):
            live = score_fluency_prosody(
                wav_path,
                {"transcript_words": timed_words},
                use_embeddings=True,
                benchmark_cpu=False,
                apply_calibration=False,
            )
        records.append({
            "row_id": row["row_id"], "audio_path": str(wav_path),
            "speaker_id": row["speaker_id"],
            "live_fluency_raw": live["fluency"],
            "live_prosody_raw": live["prosody"],
            "true_fluency": float(row["score_fluency"]) * 10.0,
            "true_prosody": float(row["score_prosodic"]) * 10.0,
            "processing_time_sec": live["processing_time_sec"],
        })
        if number % 10 == 0 or number == SAMPLE_SIZE:
            print(f"GPU live calibration scoring: {number}/{SAMPLE_SIZE}", flush=True)

    targets: dict[str, dict[str, float]] = {}
    for target in ("fluency", "prosody"):
        x = np.asarray([record[f"live_{target}_raw"] for record in records], dtype=float)
        y = np.asarray([record[f"true_{target}"] for record in records], dtype=float)
        slope, intercept = np.polyfit(x, y, deg=1)
        targets[target] = {"slope": float(slope), "intercept": float(intercept)}

    payload: dict[str, object] = {
        "method": "affine linear calibration: calibrated_score = slope * live_raw_score + intercept",
        "score_scale": "0-100",
        "base_model": "HuBERT plus handcrafted Ridge selected by grouped CV",
        "dataset": "SpeechOcean762 official train split",
        "sample_size": SAMPLE_SIZE,
        "random_seed": SEED,
        "targets": targets,
        "mean_live_scoring_sec_per_clip": float(np.mean([item["processing_time_sec"] for item in records])),
        "training_clip_ids": [str(item["row_id"]) for item in records],
    }
    calibration_path = MODEL_DIR / "fluency_prosody_calibration.json"
    calibration_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    records_path = Path(__file__).resolve().parents[1] / "results" / "models" / "live_calibration_train_300.csv"
    records_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(records).to_csv(records_path, index=False)
    elapsed = time.perf_counter() - started_all
    print(f"\nCalibration coefficients (0-100 output scale): {json.dumps(targets, indent=2)}")
    print(f"Mean live scoring time per calibration WAV: {payload['mean_live_scoring_sec_per_clip']:.3f} sec")
    print(f"300-clip GPU calibration run wall time: {elapsed:.1f} sec")
    print(f"Calibration saved: {calibration_path}")
    print(f"Training sample records: {records_path}")
    return payload


if __name__ == "__main__":
    run()
