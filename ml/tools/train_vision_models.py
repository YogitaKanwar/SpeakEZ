"""Train and export browser-compatible camera classifiers from capture CSVs."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from ml.features.vision_capture import (  # noqa: E402
    AWAY_LABELS, GAZE_FEATURES, GAZE_ON_LABELS, POSTURE_FEATURES,
    load_capture_data,
)

CAPTURE_DIR = ROOT / "data" / "capture"
RESULTS_DIR = ROOT / "results"
MODELS_DIR = ROOT / "models"
VALIDATION_PATH = RESULTS_DIR / "vision_validation.csv"
HEADERS_PATH = RESULTS_DIR / "vision_capture_headers.json"
SUMMARY_PATH = RESULTS_DIR / "vision_training_summary.json"
EXPORT_PATH = MODELS_DIR / "vision_classifier.json"
MODEL_BUNDLE_PATH = MODELS_DIR / "vision_models.joblib"
LIGHTS = {"bright", "dim"}


def _neutral_means(frame: pd.DataFrame) -> dict[tuple[str, str], dict[str, float]]:
    gaze_neutral = frame[frame["behavior"] == "look_camera"].groupby(["person_group", "lighting"])[list(GAZE_FEATURES)].mean()
    posture_neutral = frame[frame["behavior"] == "upright"].groupby(["person_group", "lighting"])[list(POSTURE_FEATURES)].mean()
    means: dict[tuple[str, str], dict[str, float]] = {}
    for person, light in frame[["person_group", "lighting"]].drop_duplicates().itertuples(index=False, name=None):
        key = (str(person), str(light))
        if key not in gaze_neutral.index or key not in posture_neutral.index:
            raise ValueError(f"Missing look_camera or upright calibration clips for group {key}")
        means[key] = {
            **{f"gaze_{name}": float(gaze_neutral.loc[key, name]) for name in GAZE_FEATURES},
            **{f"posture_{name}": float(posture_neutral.loc[key, name]) for name in POSTURE_FEATURES},
        }
    return means


def _make_feature_tables(frame: pd.DataFrame, neutral: dict[tuple[str, str], dict[str, float]]) -> tuple[pd.DataFrame, pd.DataFrame]:
    gaze = frame.loc[:, ["person_group", "lighting", "recording_id", "time_sec", "behavior", "yaw", "face_visible"]].copy()
    posture = frame.loc[:, ["person_group", "lighting", "recording_id", "time_sec", "behavior", "pose_visible"]].copy()
    for name in GAZE_FEATURES:
        if name == "face_visible":
            gaze[name] = frame[name].astype(float)
        else:
            gaze[name] = [
                float(row[name]) - neutral[(str(row["person_group"]), str(row["lighting"]))][f"gaze_{name}"]
                for _, row in frame.iterrows()
            ]
    for name in POSTURE_FEATURES:
        if name == "pose_visible":
            posture[name] = frame[name].astype(float)
        else:
            posture[name] = [
                float(row[name]) - neutral[(str(row["person_group"]), str(row["lighting"]))][f"posture_{name}"]
                for _, row in frame.iterrows()
            ]
    gaze["target"] = frame["behavior"].isin(GAZE_ON_LABELS).astype(int)
    posture["target"] = (frame["behavior"] == "upright").astype(int)
    posture = posture[frame["behavior"].isin({"upright", "slouch"})].copy()
    gaze["target_name"] = np.where(gaze["target"].eq(1), "on_camera", "away")
    posture["target_name"] = np.where(posture["target"].eq(1), "upright", "slouch")
    return gaze, posture


def _rule_predictions(frame: pd.DataFrame, neutral: dict[tuple[str, str], dict[str, float]], task: str) -> np.ndarray:
    output = []
    for row in frame.itertuples():
        values = row._asdict()
        baseline = neutral[(str(values["person_group"]), str(values["lighting"]))]
        if task == "gaze":
            dx = float(values["gaze_x"]) - baseline["gaze_gaze_x"]
            dy = float(values["gaze_y"]) - baseline["gaze_gaze_y"]
            yaw = float(values["yaw"]) - baseline["gaze_yaw"]
            pitch = float(values["pitch"]) - baseline["gaze_pitch"]
            looking = bool(values["face_visible"] > 0 and np.hypot(dx, dy) <= 0.22 and abs(yaw) < 0.35 and abs(pitch) < 0.35)
            output.append(int(looking))
        else:
            tilt = float(values["shoulder_tilt"]) - baseline["posture_shoulder_tilt"]
            lean = float(values["torso_lean"]) - baseline["posture_torso_lean"]
            upright = bool(values["pose_visible"] > 0 and abs(tilt) < 0.18 and abs(lean) < 0.28)
            output.append(int(upright))
    return np.asarray(output, dtype=int)


def _model_candidates() -> dict[str, Any]:
    return {
        "logistic_regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1500, class_weight="balanced", random_state=42)),
        "decision_tree_depth3": DecisionTreeClassifier(max_depth=3, min_samples_leaf=4, class_weight="balanced", random_state=42),
    }


def _evaluate_task(
    task: str,
    frame: pd.DataFrame,
    features: tuple[str, ...],
    split_groups: np.ndarray,
    neutral: dict[tuple[str, str], dict[str, float]],
) -> tuple[pd.DataFrame, dict[str, np.ndarray], str, Any]:
    X = frame.loc[:, features].to_numpy(dtype=float)
    y = frame["target"].to_numpy(dtype=int)
    candidates = _model_candidates()
    oof = {name: np.full(len(frame), -1, dtype=int) for name in candidates}
    splitter = LeaveOneGroupOut()
    for train_idx, test_idx in splitter.split(X, y, groups=split_groups):
        for name, estimator in candidates.items():
            model = clone(estimator)
            model.fit(X[train_idx], y[train_idx])
            oof[name][test_idx] = model.predict(X[test_idx]).astype(int)
    rule = _rule_predictions(frame, neutral, task)
    all_predictions = {**oof, "browser_threshold_rule": rule}
    records = []
    for name, predicted in all_predictions.items():
        matrix = confusion_matrix(y, predicted, labels=[0, 1])
        records.append({
            "task": task,
            "model": name,
            "validation": "leave_one_person_out" if len(np.unique(split_groups)) > 1 and task else "leave_one_lighting_condition_out",
            "n": len(y),
            "accuracy": float(accuracy_score(y, predicted)),
            "f1": float(f1_score(y, predicted, zero_division=0)),
            "confusion_matrix_labels_0_1": json.dumps(matrix.tolist()),
        })
    learned = [(f1_score(y, pred, zero_division=0), accuracy_score(y, pred), name) for name, pred in oof.items()]
    chosen_name = sorted(learned, key=lambda entry: (-entry[0], -entry[1], entry[2]))[0][2]
    chosen = _model_candidates()[chosen_name]
    chosen.fit(X, y)
    return pd.DataFrame(records), all_predictions, chosen_name, chosen


def _export_linear_model(model: Any, features: tuple[str, ...]) -> tuple[dict[str, float], float]:
    """Convert standardized logistic weights to the browser's raw-delta linear schema."""
    scaler = model.named_steps["standardscaler"]
    logistic = model.named_steps["logisticregression"]
    coef = logistic.coef_.reshape(-1)
    weights = coef / scaler.scale_
    bias = float(logistic.intercept_[0] - np.dot(weights, scaler.mean_))
    limit = max(1.0, float(np.max(np.abs(np.append(weights, bias)))) / 100.0)
    weights = weights / limit
    bias = bias / limit
    return {name: float(weight) for name, weight in zip(features, weights)}, bias


def train_and_export() -> tuple[pd.DataFrame, dict[str, Any]]:
    frame, headers, duplicate_count = load_capture_data(CAPTURE_DIR)
    neutral = _neutral_means(frame)
    gaze, posture = _make_feature_tables(frame, neutral)
    persons = sorted(frame["person_group"].unique().tolist())
    lights = sorted(frame["lighting"].unique().tolist())
    if len(persons) >= 2:
        groups = frame.groupby("recording_id")["person_group"].first()
        gaze_groups = gaze["person_group"].to_numpy()
        posture_groups = posture["person_group"].to_numpy()
        validation = "leave_one_person_out"
    elif len(lights) >= 2:
        gaze_groups = gaze["lighting"].to_numpy()
        posture_groups = posture["lighting"].to_numpy()
        validation = "leave_one_lighting_condition_out"
    else:
        raise ValueError("Need at least two people or two lighting conditions for grouped validation")
    gaze_results, gaze_oof, gaze_best, gaze_model = _evaluate_task("gaze", gaze, GAZE_FEATURES, gaze_groups, neutral)
    posture_results, posture_oof, posture_best, posture_model = _evaluate_task("posture", posture, POSTURE_FEATURES, posture_groups, neutral)
    results = pd.concat([gaze_results, posture_results], ignore_index=True)
    results["validation"] = validation
    winners = {"gaze": gaze_best, "posture": posture_best}
    results["best_cv_model"] = [row.model == winners[row.task] for row in results.itertuples()]
    results["browser_exported_model"] = results["task"].eq("posture") & results["model"].eq("logistic_regression")
    results.to_csv(VALIDATION_PATH, index=False)

    # Gaze continues to use the browser's threshold defaults; export posture LR only.
    posture_export_model = _model_candidates()["logistic_regression"].fit(
        posture.loc[:, POSTURE_FEATURES].to_numpy(dtype=float), posture["target"].to_numpy(dtype=int),
    )
    posture_weights, posture_bias = _export_linear_model(posture_export_model, POSTURE_FEATURES)
    classifier = {
        "version": 1,
        "kind": "linear",
        "gaze_weights": {},
        "posture_weights": posture_weights,
        "gaze_bias": 0.0,
        "posture_bias": posture_bias,
    }
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    EXPORT_PATH.write_text(json.dumps(classifier, indent=2) + "\n", encoding="utf-8")
    joblib.dump({
        "gaze_best_cv": gaze_model, "posture_best_cv": posture_model,
        "posture_browser_export": posture_export_model,
        "neutral": neutral,
    }, MODELS_DIR / "vision_models.joblib")
    # Save per-row predictions and split identifiers to make errors inspectable.
    gaze_rows = gaze[["recording_id", "person_group", "lighting", "time_sec", "behavior", "target"]].copy()
    for name, predictions in gaze_oof.items():
        gaze_rows[f"{name}_prediction"] = predictions
    gaze_rows["browser_threshold_rule_prediction"] = gaze_oof["browser_threshold_rule"]
    posture_rows = posture[["recording_id", "person_group", "lighting", "time_sec", "behavior", "target"]].copy()
    for name, predictions in posture_oof.items():
        posture_rows[f"{name}_prediction"] = predictions
    posture_rows["browser_threshold_rule_prediction"] = posture_oof["browser_threshold_rule"]
    pd.concat([gaze_rows.assign(task="gaze"), posture_rows.assign(task="posture")], ignore_index=True).to_csv(RESULTS_DIR / "vision_oof_predictions.csv", index=False)
    summary = {
        "capture_rows": len(frame), "deduplicated_files": duplicate_count,
        "recordings": int(frame["recording_id"].nunique()),
        "person_groups": persons, "lighting_conditions": lights,
        "validation": validation,
        "headers_by_file": headers,
        "actual_gaze_features": list(GAZE_FEATURES),
        "actual_posture_features": list(POSTURE_FEATURES),
        "gaze_target": "look_camera/upright/slouch => on_camera; other labels => away",
        "posture_target": "upright vs slouch only",
        "selected_models": winners,
        "browser_export_models": {"gaze": "existing browser threshold rules", "posture": "logistic_regression"},
        "browser_export_note": "The JSON carries posture-only logistic weights. Gaze remains on frontend thresholds (gaze 0.22, head 0.35, tilt 0.18, lean 0.28). The current frontend uses defaults directly and does not yet load this JSON artifact.",
        "rule_thresholds": {"gaze": 0.22, "head": 0.35, "tilt": 0.18, "lean": 0.28},
        "calibration": "neutral means from look_camera and upright clips per person/lighting group; deployment uses browser calibration baseline",
        "export": str(EXPORT_PATH),
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    HEADERS_PATH.write_text(json.dumps(headers, indent=2) + "\n", encoding="utf-8")
    SUMMARY_PATH.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return results, summary


def main() -> None:
    results, summary = train_and_export()
    print(f"Capture rows: {summary['capture_rows']}; deduplicated export files: {summary['deduplicated_files']}; recordings: {summary['recordings']}")
    print(f"Validation: {summary['validation']}; person groups: {len(summary['person_groups'])}; lighting conditions: {summary['lighting_conditions']}")
    print(results.to_string(index=False, float_format=lambda value: f"{value:.3f}"))
    print(f"Best CV models: {summary['selected_models']}")
    print(f"Methods: {summary['browser_export_models']}")
    print(f"Exported browser classifier: {EXPORT_PATH}")


if __name__ == "__main__":
    main()
