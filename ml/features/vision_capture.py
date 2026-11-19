"""Capture CSV loading and per-second browser-camera aggregation."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

import numpy as np
import pandas as pd

LABELS = ("look_camera", "look_down", "look_side", "head_turned", "upright", "slouch", "glances")
GAZE_ON_LABELS = {"look_camera", "upright", "slouch"}
AWAY_LABELS = {"look_down", "look_side", "head_turned", "glances"}
GAZE_FEATURES = ("gaze_x", "gaze_y", "yaw", "pitch", "roll", "face_x", "face_y", "face_visible")
POSTURE_FEATURES = ("shoulder_tilt", "torso_lean", "pose_visible")
REQUIRED_COLUMNS = {"time_sec", "label", *GAZE_FEATURES, *POSTURE_FEATURES}
FILE_RE = re.compile(r"^speakez-(bright|dim)-(.+?)-(\d{13})[-_]*$")


def load_capture_data(data_dir: str | Path) -> tuple[pd.DataFrame, dict[str, list[str]], int]:
    """Load CSVs using their observed headers and deduplicate duplicate exports.

    Person groups are inferred from the two timestamp series used by the
    capture filenames. Lighting and behaviour are taken from each filename;
    row-level labels are checked against that filename label.
    """
    root = Path(data_dir)
    files = sorted(root.glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"No capture CSV files in {root}")
    headers: dict[str, list[str]] = {}
    frames: list[pd.DataFrame] = []
    seen_recordings: set[tuple[str, str, str]] = set()
    duplicates = 0
    for path in files:
        match = FILE_RE.match(path.stem)
        if not match:
            raise ValueError(f"Capture filename does not include lighting, behaviour, and timestamp: {path.name}")
        lighting, filename_label, timestamp = match.groups()
        if filename_label not in LABELS:
            raise ValueError(f"Unknown behavior label in filename: {filename_label}")
        recording_key = (timestamp, lighting, filename_label)
        if recording_key in seen_recordings:
            duplicates += 1
            continue
        seen_recordings.add(recording_key)
        frame = pd.read_csv(path)
        headers[path.name] = frame.columns.tolist()
        missing = REQUIRED_COLUMNS - set(frame.columns)
        if missing:
            raise ValueError(f"{path.name} missing observed required columns: {sorted(missing)}")
        actual_labels = set(frame["label"].dropna().astype(str).unique())
        if actual_labels != {filename_label}:
            raise ValueError(f"Row labels in {path.name} disagree with the filename: {sorted(actual_labels)}")
        for column in REQUIRED_COLUMNS - {"label"}:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
        if frame[list(REQUIRED_COLUMNS - {"label"})].isna().any().any():
            raise ValueError(f"Non-numeric or missing landmark values in {path.name}")
        frame["lighting"] = lighting
        frame["behavior"] = filename_label
        frame["person_group"] = timestamp[:6]
        frame["recording_id"] = timestamp
        frame["source_file"] = path.name
        frames.append(frame)
    return pd.concat(frames, ignore_index=True), headers, duplicates


def _event_ranges(times: np.ndarray, state: np.ndarray, interval_sec: float, min_duration: float) -> list[dict[str, float]]:
    events: list[dict[str, float]] = []
    start: float | None = None
    prior_end: float | None = None
    for time_sec, active in zip(times, state):
        t = float(time_sec)
        if active:
            if start is None:
                start = t
            prior_end = t + interval_sec
        elif start is not None:
            end = prior_end if prior_end is not None else t
            if end - start >= min_duration:
                events.append({"start": round(start, 3), "end": round(end, 3)})
            start = prior_end = None
    if start is not None and prior_end is not None and prior_end - start >= min_duration:
        events.append({"start": round(start, 3), "end": round(prior_end, 3)})
    return events


def predictions_to_webcam(
    predictions: pd.DataFrame | list[dict[str, Any]],
    *,
    duration_sec: float | None = None,
    interval_sec: float = 1.0,
    min_event_sec: float = 0.7,
) -> dict[str, Any]:
    """Turn per-second labels into the webcam aggregate contract fields.

    Expected columns are ``time_sec``, ``on_camera`` and ``upright``; ``yaw``
    is optional and used only for the aggregate head-pose variance.
    """
    frame = predictions.copy() if isinstance(predictions, pd.DataFrame) else pd.DataFrame(predictions)
    required = {"time_sec", "on_camera", "upright"}
    if not required.issubset(frame.columns):
        raise ValueError(f"Predictions need columns: {sorted(required)}")
    if frame.empty:
        return {
            "enabled": True, "gaze_ratio": None, "head_pose_var": None,
            "posture_score": None, "away_events": [], "slouch_events": [],
        }
    frame = frame.sort_values("time_sec").reset_index(drop=True)
    times = pd.to_numeric(frame["time_sec"], errors="raise").to_numpy(dtype=float)
    on_camera = frame["on_camera"].astype(bool).to_numpy()
    upright = frame["upright"].astype(bool).to_numpy()
    if duration_sec is not None:
        valid = (times >= 0) & (times <= float(duration_sec))
        frame, times, on_camera, upright = frame.loc[valid], times[valid], on_camera[valid], upright[valid]
    if len(times) == 0:
        return {
            "enabled": True, "gaze_ratio": None, "head_pose_var": None,
            "posture_score": None, "away_events": [], "slouch_events": [],
        }
    head_pose_var = None
    if "yaw" in frame.columns:
        yaw = pd.to_numeric(frame["yaw"], errors="coerce").dropna().to_numpy(dtype=float)
        if len(yaw):
            head_pose_var = float(np.var(yaw))
    return {
        "enabled": True,
        "gaze_ratio": float(np.mean(on_camera)),
        "head_pose_var": head_pose_var,
        "posture_score": float(np.mean(upright)),
        "away_events": _event_ranges(times, ~on_camera, interval_sec, min_event_sec),
        "slouch_events": _event_ranges(times, ~upright, interval_sec, min_event_sec),
    }


__all__ = [
    "LABELS", "GAZE_ON_LABELS", "AWAY_LABELS", "GAZE_FEATURES", "POSTURE_FEATURES",
    "load_capture_data", "predictions_to_webcam",
]
