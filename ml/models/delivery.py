"""Live delivery scoring from the best simple, interpretable model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np

ML_DIR = Path(__file__).resolve().parents[1]
MODEL_PATH = ML_DIR / "models" / "delivery_simple.joblib"
CONFIG_PATH = ML_DIR / "config" / "fusion.json"
FEATURE_TEXT = {
    "fluency_score": "fluency model score",
    "prosody_score": "prosody model score",
    "filler_rate": "filler rate",
}


def load_delivery_model(path: str | Path = MODEL_PATH) -> dict[str, Any] | None:
    """Load the selected small delivery model once at API import."""
    path = Path(path)
    return joblib.load(path) if path.is_file() else None


def _camera_weight() -> float:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return float(np.clip(config.get("camera_rule_weight", 0.20), 0.0, 1.0))


def _audio_prediction(bundle: dict[str, Any], features: dict[str, Any]) -> float:
    coefficients = bundle["coefficients"]
    value = float(coefficients["intercept"])
    for name in ("fluency_score", "prosody_score", "filler_rate"):
        value += float(coefficients.get(name, 0.0)) * float(features.get(name) or 0.0)
    return float(np.clip(value, 0.0, 100.0))


def score_delivery(
    bundle: dict[str, Any] | None,
    features: dict[str, Any],
    *,
    webcam_enabled: bool = False,
    gaze_ratio: float | None = None,
    posture_score: float | None = None,
) -> tuple[float | None, dict[str, Any]]:
    """Score from audio, adding the configured fixed camera blend when enabled."""
    if bundle is None:
        return None, {"variant": "unavailable", "camera_weight_source": "none"}
    audio_score = _audio_prediction(bundle, features)
    if not webcam_enabled:
        return audio_score, {
            "variant": "audio_only", "audio_score": audio_score,
            "camera_weight_source": "none",
        }
    if gaze_ratio is None or posture_score is None:
        raise ValueError("webcam scoring requires gaze_ratio and posture_score")
    weight = _camera_weight()
    camera_score = 50.0 * (float(gaze_ratio) + float(posture_score))
    combined = (1.0 - weight) * audio_score + weight * camera_score
    return float(np.clip(combined, 0.0, 100.0)), {
        "variant": "audio_plus_camera",
        "audio_score": audio_score,
        "camera_score": camera_score,
        "camera_weight": weight,
        "camera_weight_source": "fixed_rule_config_not_learned",
    }


def explain_delivery(
    bundle: dict[str, Any] | None,
    features: dict[str, Any],
    *,
    filler_events: list[dict[str, Any]] | None = None,
    webcam_enabled: bool = False,
) -> list[dict[str, Any]]:
    """Explain coefficient times deviation from each feature's training mean."""
    if bundle is None:
        return []
    means = bundle["training_mean"]
    coefficients = bundle["coefficients"]
    factor = 1.0 - (_camera_weight() if webcam_enabled else 0.0)
    events = filler_events or []
    items: list[tuple[str, float]] = []
    for name in ("fluency_score", "prosody_score", "filler_rate"):
        value = float(features.get(name) or 0.0)
        mean = float(means.get(name, 0.0))
        impact = float(coefficients.get(name, 0.0)) * (value - mean) * factor
        if abs(impact) > 1e-8:
            items.append((name, impact))

    output = []
    for name, impact in sorted(items, key=lambda item: abs(item[1]), reverse=True)[:3]:
        value = float(features.get(name) or 0.0)
        mean = float(means.get(name, 0.0))
        above = value >= mean
        timestamp = None
        if name == "filler_rate" and events:
            timestamp = round(float(events[0].get("start", 0.0)), 3)
        output.append({
            "feature": name,
            "direction": "up" if impact >= 0 else "down",
            "impact": round(float(impact), 2),
            "text": (
                f"Your {FEATURE_TEXT[name]} is {'above' if above else 'below'} the training average, "
                f"which {'raises' if impact >= 0 else 'lowers'} the predicted delivery score "
                f"by about {abs(impact):.1f} points."
            ),
            "timestamp": timestamp,
        })
    return output


__all__ = ["MODEL_PATH", "load_delivery_model", "score_delivery", "explain_delivery"]
