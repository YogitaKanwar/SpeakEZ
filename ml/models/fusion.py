"""Small, inspectable audio-score fusion model for interview delivery."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_selection import SelectKBest, f_regression
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.model_selection import GridSearchCV, KFold, LeaveOneGroupOut, LeaveOneOut
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error
from scipy.stats import spearmanr

ML_DIR = Path(__file__).resolve().parents[1]
MODEL_PATH = ML_DIR / "models" / "fusion_audio.joblib"
CONFIG_PATH = ML_DIR / "config" / "fusion.json"
FEATURES = [
    "fluency_score", "prosody_score", "filler_rate", "repetition_rate", "wpm",
    "pause_ratio", "avg_pause_sec", "pitch_std", "energy_std",
]
FEATURE_TEXT = {
    "fluency_score": "fluency model score",
    "prosody_score": "prosody model score",
    "filler_rate": "filler rate",
    "repetition_rate": "repetition rate",
    "wpm": "speaking pace (words per minute)",
    "pause_ratio": "time spent paused",
    "avg_pause_sec": "average pause length",
    "pitch_std": "pitch variation",
    "energy_std": "voice energy variation",
}


def make_pipeline(n_features: int, max_features: int = 5) -> Pipeline:
    """Create a fully fold-local preprocessing and feature-selection pipeline."""
    return Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
        ("select", SelectKBest(score_func=f_regression, k=min(max_features, n_features))),
        ("ridge", Ridge()),
    ])


def fit_fusion_model(
    X: pd.DataFrame,
    y: pd.Series | np.ndarray,
    *,
    cv: Any | None = None,
    max_features: int = 5,
    random_state: int = 42,
) -> dict[str, Any]:
    """Fit Ridge and select both alpha and feature count by cross-validation."""
    frame = X.loc[:, FEATURES].astype(float)
    target = np.asarray(y, dtype=float)
    if len(frame) < 3 or len(target) != len(frame):
        raise ValueError("Fusion training needs at least 3 aligned clips")
    cv = cv or KFold(n_splits=min(5, len(frame)), shuffle=True, random_state=random_state)
    pipe = make_pipeline(len(FEATURES), max_features)
    grid = GridSearchCV(
        pipe,
        {
            "select__k": list(range(1, min(max_features, len(FEATURES)) + 1)),
            "ridge__alpha": [0.1, 1.0, 10.0, 100.0],
        },
        scoring="neg_mean_absolute_error",
        cv=cv,
        n_jobs=1,
        refit=True,
    )
    grid.fit(frame, target)
    return {
        "model": grid.best_estimator_,
        "feature_names": FEATURES.copy(),
        "selected_features": [
            name for name, selected in zip(FEATURES, grid.best_estimator_.named_steps["select"].get_support())
            if selected
        ],
        "best_params": dict(grid.best_params_),
        "training_mean": frame.mean(axis=0).to_dict(),
        "metadata": {
            "target_scale": "human overall rating 1-5 rescaled linearly to 0-100",
            "feature_selection": "SelectKBest(f_regression) inside CV; at most 5 features",
            "model": "StandardScaler + Ridge",
            "camera_weight_source": "fixed rule in ml/config/fusion.json; not learned",
        },
    }


def _predict_audio(model_bundle: dict[str, Any], feature_values: dict[str, Any]) -> float:
    model = model_bundle["model"]
    row = pd.DataFrame([{name: feature_values.get(name, np.nan) for name in FEATURES}])
    return float(np.clip(model.predict(row)[0], 0.0, 100.0))


def _rule_weight() -> float:
    if not CONFIG_PATH.exists():
        return 0.20
    settings = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return float(settings.get("camera_rule_weight", 0.20))


def score_fusion(
    model_bundle: dict[str, Any] | None,
    feature_values: dict[str, Any],
    *,
    webcam_enabled: bool = False,
    gaze_ratio: float | None = None,
    posture_score: float | None = None,
) -> tuple[float | None, dict[str, Any]]:
    """Return audio-only or fixed-rule audio-plus-camera score and metadata."""
    if model_bundle is None:
        return None, {"variant": "unavailable", "camera_weight_source": "none"}
    audio = _predict_audio(model_bundle, feature_values)
    metadata = {"variant": "audio_only", "audio_score": audio, "camera_weight_source": "none"}
    if not webcam_enabled:
        return audio, metadata
    if gaze_ratio is None or posture_score is None:
        raise ValueError("webcam fusion requires gaze_ratio and posture_score")
    camera_weight = min(1.0, max(0.0, _rule_weight()))
    camera = 50.0 * (float(gaze_ratio) + float(posture_score))
    score = (1.0 - camera_weight) * audio + camera_weight * camera
    metadata = {
        "variant": "audio_plus_camera",
        "audio_score": audio,
        "camera_score": camera,
        "camera_weight": camera_weight,
        "camera_weight_source": "fixed_rule_config_not_learned",
    }
    return float(np.clip(score, 0.0, 100.0)), metadata


def _coefficient_contributions(
    model_bundle: dict[str, Any], feature_values: dict[str, Any],
) -> tuple[dict[str, float], str]:
    pipe = model_bundle["model"]
    row = pd.DataFrame([{name: feature_values.get(name, np.nan) for name in FEATURES}])
    imputer, scaler, selector, ridge = (pipe.named_steps[key] for key in ("imputer", "scaler", "select", "ridge"))
    raw = imputer.transform(row)
    standardized = scaler.transform(raw)
    selected_values = selector.transform(standardized)[0]
    names = np.asarray(FEATURES)[selector.get_support()]
    coefficient_effects = np.asarray(ridge.coef_).reshape(-1) * selected_values
    method = "coefficient_deviation"
    try:
        # SHAP's linear explainer uses zero (the training mean after scaling) as baseline.
        import shap
        explainer = shap.LinearExplainer(ridge, np.zeros((1, len(names))))
        shap_values = np.asarray(explainer.shap_values(selected_values.reshape(1, -1))).reshape(-1)
        if len(shap_values) == len(names) and np.all(np.isfinite(shap_values)):
            coefficient_effects = shap_values
            method = "shap_linear"
    except Exception:
        pass
    return dict(zip(names.tolist(), coefficient_effects.astype(float).tolist())), method


def explain_fusion(
    model_bundle: dict[str, Any] | None,
    feature_values: dict[str, Any],
    *,
    filler_events: list[dict[str, Any]] | None = None,
    pause_events: list[dict[str, Any]] | None = None,
    webcam_enabled: bool = False,
    gaze_ratio: float | None = None,
    posture_score: float | None = None,
) -> list[dict[str, Any]]:
    """Explain the top three learned audio contributions with optional evidence times."""
    if model_bundle is None:
        return []
    contributions, method = _coefficient_contributions(model_bundle, feature_values)
    camera_weight = _rule_weight() if webcam_enabled else 0.0
    factor = 1.0 - camera_weight
    filler_events = filler_events or []
    pause_events = pause_events or []
    explanations: list[dict[str, Any]] = []
    for feature, raw_impact in sorted(contributions.items(), key=lambda item: abs(item[1]), reverse=True)[:3]:
        impact = raw_impact * factor
        direction = "up" if impact >= 0 else "down"
        event: dict[str, Any] | None = None
        if feature in ("filler_rate", "repetition_rate") and filler_events:
            event = filler_events[0]
        elif feature in ("pause_ratio", "avg_pause_sec") and pause_events:
            event = pause_events[0]
        timestamp = None
        if event is not None:
            timestamp = round(float(event.get("start", 0.0)), 3)
        value = feature_values.get(feature)
        mean = model_bundle.get("training_mean", {}).get(feature)
        comparison = "above" if value is not None and mean is not None and float(value) > float(mean) else "below"
        text = (
            f"Your {FEATURE_TEXT.get(feature, feature)} is {comparison} the training average, "
            f"which {'raises' if impact >= 0 else 'lowers'} the predicted overall score by "
            f"about {abs(impact):.1f} points."
        )
        if method == "shap_linear":
            text += " (SHAP linear attribution.)"
        explanations.append({
            "feature": feature,
            "direction": direction,
            "impact": round(float(impact), 2),
            "text": text,
            "timestamp": timestamp,
        })
    return explanations


def load_fusion_model(path: str | Path = MODEL_PATH) -> dict[str, Any] | None:
    """Load the fitted audio model once; return None before the first training run."""
    source = Path(path)
    if not source.is_file():
        return None
    return joblib.load(source)


__all__ = [
    "FEATURES", "MODEL_PATH", "fit_fusion_model", "score_fusion",
    "explain_fusion", "load_fusion_model",
]
