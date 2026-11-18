"""Extract the 24 interview clips, fit fusion, and save validation artifacts.

The tool caches each processed clip in results/fusion_audio_features.csv so an
interrupted run can resume. Supply script-number question text in a JSON object
such as {"1": "Question one", "2": "Question two"}; no questions are guessed.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
import zipfile
import xml.etree.ElementTree as ET
import wave
from pathlib import Path
from typing import Any

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import lsq_linear
from scipy.stats import spearmanr
from sklearn.model_selection import LeaveOneGroupOut, LeaveOneOut
from sklearn.metrics import mean_absolute_error

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from ml.models.fusion import FEATURES, MODEL_PATH, fit_fusion_model  # noqa: E402

KEY_PATH = ROOT / "samples" / "interviews" / "rating_key_PRIVATE.csv"
WAV_DIR = ROOT / "samples" / "interviews" / "wav"
RATING_A = ROOT / "tools" / "rating_kit" / "ratings_person_a.xlsx"
RATING_B = ROOT / "tools" / "rating_kit" / "ratings_person_b.csv"
RESULT_DIR = ROOT / "results"
FEATURE_CACHE = RESULT_DIR / "fusion_audio_features.csv"
MERGED_RATINGS = RESULT_DIR / "interview_ratings_merged.csv"
RESULTS_CSV = RESULT_DIR / "fusion_results.csv"
PLOT_PATH = RESULT_DIR / "fusion_predicted_vs_human.png"


def _read_xlsx_first_sheet(path: Path) -> pd.DataFrame:
    """Read a simple one-sheet rating workbook without requiring openpyxl."""
    try:
        return pd.read_excel(path, engine="openpyxl")
    except ImportError:
        pass
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as workbook:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in workbook.namelist():
            strings_root = ET.fromstring(workbook.read("xl/sharedStrings.xml"))
            shared = ["".join(node.itertext()) for node in strings_root.findall("m:si", ns)]
        sheet_path = "xl/worksheets/sheet1.xml"
        sheet_root = ET.fromstring(workbook.read(sheet_path))
    rows: list[list[Any]] = []
    for row in sheet_root.findall(".//m:row", ns):
        values: dict[int, Any] = {}
        for cell in row.findall("m:c", ns):
            ref = cell.attrib.get("r", "")
            letters = "".join(character for character in ref if character.isalpha())
            column = 0
            for character in letters:
                column = column * 26 + ord(character.upper()) - ord("A") + 1
            column -= 1
            value = cell.find("m:v", ns)
            text = value.text if value is not None else ""
            if cell.attrib.get("t") == "s" and text:
                text = shared[int(text)]
            values[column] = text
        rows.append([values.get(index, "") for index in range(max(values, default=-1) + 1)])
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows[1:], columns=rows[0])


def _read_ratings() -> pd.DataFrame:
    """Join both completed rating sheets and normalize sum-style overall scores."""
    if not RATING_A.is_file() or not RATING_B.is_file() or not KEY_PATH.is_file():
        raise FileNotFoundError("Expected A xlsx, B csv, and private rating key under ml/samples/interviews")
    person_a = _read_xlsx_first_sheet(RATING_A)[["clip_id", "fluency", "vocal_delivery", "overall"]]
    person_b = pd.read_csv(RATING_B, dtype={"clip_id": str})[["clip_id", "fluency", "vocal_delivery", "body_language", "overall"]]
    key_frame = pd.read_csv(KEY_PATH, dtype={"clip_id": str})
    key_columns = ["clip_id", "original_name", "person", "script_number"]
    if "intended_style" in key_frame:
        key_columns.append("intended_style")
    key = key_frame[key_columns]
    person_a["clip_id"] = person_a["clip_id"].astype(str)
    for frame in (person_a, person_b):
        for column in ("fluency", "vocal_delivery", "overall"):
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    person_b["body_language"] = pd.to_numeric(person_b["body_language"], errors="coerce")
    b_score = pd.to_numeric(person_b["overall"], errors="coerce").astype(float).copy()
    # The supplied B sheet's overall column is the sum of three rubric ratings.
    sum_match = b_score.gt(5) & np.isclose(
        b_score,
        person_b["fluency"] + person_b["vocal_delivery"] + person_b["body_language"],
        equal_nan=False,
    )
    b_score.loc[sum_match] /= 3.0
    person_b["overall_normalized"] = b_score
    person_b["overall_was_sum"] = sum_match.to_numpy()
    merged = key.merge(person_a.rename(columns={
        "fluency": "fluency_a", "vocal_delivery": "vocal_delivery_a", "overall": "overall_a",
    }), on="clip_id", how="left", validate="one_to_one")
    merged = merged.merge(person_b[["clip_id", "fluency", "vocal_delivery", "overall_normalized", "overall_was_sum"]].rename(columns={
        "fluency": "fluency_b", "vocal_delivery": "vocal_delivery_b", "overall_normalized": "overall_b_normalized",
    }), on="clip_id", how="left", validate="one_to_one")
    merged["overall_rating_1_to_5"] = merged[["overall_a", "overall_b_normalized"]].mean(axis=1, skipna=True)
    merged["rating_count"] = merged[["overall_a", "overall_b_normalized"]].notna().sum(axis=1)
    if merged["overall_rating_1_to_5"].isna().any():
        missing = merged.loc[merged["overall_rating_1_to_5"].isna(), "clip_id"].tolist()
        raise ValueError(f"No overall rating for clips: {missing}")
    if not merged["overall_rating_1_to_5"].between(1.0, 5.0).all():
        raise ValueError("Normalized overall labels must be on the 1–5 scale")
    merged["target_0_to_100"] = merged["overall_rating_1_to_5"] * 20.0
    merged["rating_note"] = np.select(
        [merged["rating_count"] < 2, merged["overall_was_sum"].fillna(False).astype(bool)],
        ["available rater only", "mean of A overall and B three-item average (B overall cell stored as sum)"],
        default="mean of A and B overall scores on the 1-5 scale",
    )
    return merged


def _questions(path: Path | None) -> dict[str, str]:
    source = path or (ROOT / "config" / "fusion_questions.json")
    if not source.exists():
        return {}
    loaded = json.loads(source.read_text(encoding="utf-8"))
    return {str(key): str(value) for key, value in loaded.items() if value}


def extract_features(
    ratings: pd.DataFrame,
    question_map: dict[str, str],
    *,
    force: bool = False,
) -> pd.DataFrame:
    """Run the same API path used live and persist one clip at a time."""
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    if FEATURE_CACHE.is_file() and not force:
        cached = pd.read_csv(FEATURE_CACHE)
    else:
        cached = pd.DataFrame()
    rows = {str(row["clip_id"]): row.to_dict() for _, row in cached.iterrows()} if not cached.empty else {}
    if not question_map:
        print("Question mapping unavailable: using empty question prompts; relevance is skipped.", file=sys.stderr)
    def cached_prompt_matches(item: pd.Series) -> bool:
        cached_row = rows.get(str(item["clip_id"]))
        expected = question_map.get(str(int(item["script_number"])), "")
        cached_question = cached_row.get("question_text", "") if cached_row is not None else None
        if pd.isna(cached_question):
            cached_question = ""
        return cached_row is not None and str(cached_question) == expected

    prompt_mismatch = [str(item["clip_id"]) for _, item in ratings.iterrows() if not cached_prompt_matches(item)]
    for stale_id in prompt_mismatch:
        rows.pop(stale_id, None)
    todo = ratings[ratings["clip_id"].astype(str).isin(prompt_mismatch)]
    if todo.empty:
        feature_frame = pd.DataFrame(rows.values())
        return ratings.merge(feature_frame, on="clip_id", how="inner", validate="one_to_one")

    from ml import config
    from ml import api
    device = api._audio._WHISPER_DEVICE or config.DEVICE
    compute = api._audio._WHISPER_COMPUTE_TYPE or config.COMPUTE_TYPE

    for index, (_, item) in enumerate(todo.iterrows(), start=1):
        clip_id = str(item["clip_id"])
        wav_path = WAV_DIR / str(item["original_name"])
        if not wav_path.is_file():
            raise FileNotFoundError(f"Audio missing for {clip_id}")
        script_number = str(int(item["script_number"]))
        question = question_map.get(script_number, "")
        output = api.process_audio(
            str(wav_path),
            device=device,
            compute_type=compute,
            metadata={
                "session_id": "fusion-training", "answer_id": clip_id,
                "mode": "full_30", "question_text": question,
                "target_skill": "delivery", "difficulty": 2,
                "webcam_enabled": False, "webcam_metrics": None,
                # A rubric callback is not configured for this offline run.
                "skip_relevance": True,
            },
            assess_answer=lambda _answer: {},
        )
        with wave.open(str(wav_path), "rb") as wav:
            duration_sec = wav.getnframes() / wav.getframerate()
        values: dict[str, Any] = {
            "clip_id": clip_id,
            "speaker_id": str(item["person"]),
            "script_number": script_number,
            "question_text": question,
            "duration_sec": float(duration_sec),
            "fluency_score": float(output["scores"]["fluency"]),
            "prosody_score": float(output["scores"]["prosody"]),
            "filler_events_json": json.dumps(output["speech"]["filler_events"]),
            "pause_events_json": json.dumps(output["speech"]["pause_events"]),
            "relevance_available": output["scores"]["relevance"] is not None,
        }
        values.update({name: output["audio_features"][name] for name in (
            "filler_rate", "repetition_rate", "wpm", "pause_ratio", "avg_pause_sec",
            "pitch_std", "energy_std",
        )})
        rows[clip_id] = values
        pd.DataFrame(rows.values()).sort_values("clip_id").to_csv(FEATURE_CACHE, index=False)
        print(f"Processed {index}/{len(todo)}: {clip_id}", flush=True)
    feature_frame = pd.DataFrame(rows.values())
    return ratings.merge(feature_frame, on="clip_id", how="inner", validate="one_to_one")


def _metrics(y_true: np.ndarray, prediction: np.ndarray) -> tuple[float, float]:
    rho = spearmanr(y_true, prediction).statistic if len(np.unique(prediction)) > 1 else np.nan
    return float(mean_absolute_error(y_true, prediction)), float(rho)


SIMPLE_CANDIDATES = (
    "mean_fluency_prosody",
    "calibrated_mean",
    "calibrated_mean_filler_penalty",
)


def _fit_simple_parameters(name: str, X_train: pd.DataFrame, y_train: np.ndarray) -> dict[str, float]:
    """Fit the requested two or three linear parameters on a training fold."""
    if name == "mean_fluency_prosody":
        return {"intercept": 0.0, "base_slope": 1.0, "filler_penalty": 0.0}
    base = X_train[["fluency_score", "prosody_score"]].mean(axis=1).to_numpy(dtype=float)
    if name == "calibrated_mean":
        design = np.column_stack([np.ones(len(base)), base])
        intercept, slope = np.linalg.lstsq(design, y_train, rcond=None)[0]
        return {"intercept": float(intercept), "base_slope": float(slope), "filler_penalty": 0.0}
    if name == "calibrated_mean_filler_penalty":
        design = np.column_stack([np.ones(len(base)), base, X_train["filler_rate"].to_numpy(dtype=float)])
        fitted = lsq_linear(
            design, y_train,
            bounds=([-np.inf, -np.inf, -np.inf], [np.inf, np.inf, 0.0]),
        ).x
        return {"intercept": float(fitted[0]), "base_slope": float(fitted[1]), "filler_penalty": float(fitted[2])}
    raise ValueError(f"Unknown simple candidate: {name}")


def _predict_simple(name: str, X: pd.DataFrame, params: dict[str, float]) -> np.ndarray:
    base = X[["fluency_score", "prosody_score"]].mean(axis=1).to_numpy(dtype=float)
    values = params["intercept"] + params["base_slope"] * base + params["filler_penalty"] * X["filler_rate"].to_numpy(dtype=float)
    return np.clip(values, 0.0, 100.0)


def _delivery_bundle(name: str, params: dict[str, float], X: pd.DataFrame) -> dict[str, Any]:
    """Convert the base-score parameters to per-feature linear coefficients."""
    slope = params["base_slope"]
    return {
        "model_name": name,
        "coefficients": {
            "intercept": params["intercept"],
            "fluency_score": slope / 2.0,
            "prosody_score": slope / 2.0,
            "filler_rate": params["filler_penalty"],
        },
        "training_mean": {name: float(X[name].mean()) for name in (
            "fluency_score", "prosody_score", "filler_rate",
        )},
        "fit_parameters": params,
        "metadata": {
            "target_scale": "human overall 1-5 mapped to 0-100",
            "selected_by": "lowest leave-one-speaker-out MAE among simple candidates",
            "feature_selection": "none; fixed 2- or 3-parameter candidates",
            "camera_weight_source": "fixed_rule_config_not_learned",
            "audio_plus_camera_validation": "not fitted; no synchronized camera clips",
        },
    }


def evaluate(X: pd.DataFrame, y: np.ndarray, groups: np.ndarray, method: str) -> tuple[pd.DataFrame, list[dict[str, Any]], pd.DataFrame]:
    """Evaluate Ridge and requested simple candidates with honest OOF predictions."""
    if method == "leave_one_speaker_out":
        splitter = LeaveOneGroupOut()
        folds = splitter.split(X, y, groups=groups)
    else:
        splitter = LeaveOneOut()
        folds = splitter.split(X, y)
    prediction_names = [
        "ridge_max5_exploratory", "predict_mean", *SIMPLE_CANDIDATES,
        "fluency_model_alone",
    ]
    predictions = {name: np.full(len(y), np.nan) for name in prediction_names}
    fold_info: list[dict[str, Any]] = []
    for train_idx, test_idx in folds:
        bundle = fit_fusion_model(X.iloc[train_idx], y[train_idx])
        model = bundle["model"]
        predictions["ridge_max5_exploratory"][test_idx] = model.predict(X.iloc[test_idx][FEATURES]).clip(0.0, 100.0)
        predictions["predict_mean"][test_idx] = float(np.mean(y[train_idx]))
        predictions["fluency_model_alone"][test_idx] = X.iloc[test_idx]["fluency_score"].clip(0.0, 100.0)
        for name in SIMPLE_CANDIDATES:
            params = _fit_simple_parameters(name, X.iloc[train_idx], y[train_idx])
            predictions[name][test_idx] = _predict_simple(name, X.iloc[test_idx], params)
        fold_info.append({"train_n": len(train_idx), "test_n": len(test_idx), "best_params": bundle["best_params"]})
    records: list[dict[str, Any]] = []
    for name, values in predictions.items():
        mae, rho = _metrics(y, values)
        records.append({"validation": method, "model": name, "n": len(y), "mae": mae, "spearman": rho})
    prediction_frame = pd.DataFrame({"row_index": np.arange(len(y)), "actual": y, **predictions})
    return pd.DataFrame(records), fold_info, prediction_frame


def build_artifacts(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compare simple candidates and exploratory Ridge, then save live artifacts."""
    X = frame.loc[:, FEATURES].astype(float)
    y = frame["target_0_to_100"].to_numpy(dtype=float)
    groups = frame["speaker_id"].astype(str).to_numpy()
    loso_metrics, _, loso_prediction_frame = evaluate(X, y, groups, "leave_one_speaker_out")
    loco_metrics, _, loco_prediction_frame = evaluate(X, y, groups, "leave_one_clip_out")
    winner = loso_metrics[loso_metrics["model"].isin(SIMPLE_CANDIDATES)].sort_values("mae").iloc[0]["model"]
    loso_metrics["live_selected"] = loso_metrics["model"].eq(winner)
    loco_metrics["live_selected"] = loco_metrics["model"].eq(winner)
    results = pd.concat([loso_metrics, loco_metrics], ignore_index=True)
    final_params = _fit_simple_parameters(winner, X, y)
    final = _delivery_bundle(winner, final_params, X)
    final["metadata"].update({
        "clips": len(frame),
        "speaker_group_count": len(set(groups)),
        "rater_source": "A workbook plus B CSV; mean of the two 1-5 overall ratings",
        "question_text_available": bool(frame["question_text"].astype(str).str.strip().any()),
        "relevance_used_as_feature": False,
    })
    model_path = ROOT / "models" / "delivery_simple.joblib"
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(final, model_path)
    # Preserve the original Ridge result as an explicitly exploratory artifact.
    ridge_model = fit_fusion_model(X, y, cv=LeaveOneOut())
    ridge_model["metadata"].update({"role": "exploratory_only_not_used_for_delivery_overall"})
    joblib.dump(ridge_model, MODEL_PATH)
    results.to_csv(RESULTS_CSV, index=False)
    prediction = loco_prediction_frame[winner].to_numpy(dtype=float)
    for prediction_frame in (loso_prediction_frame, loco_prediction_frame):
        prediction_frame["clip_id"] = frame["clip_id"].to_numpy()
        prediction_frame["selected_live_candidate"] = winner
    loso_prediction_frame.to_csv(RESULT_DIR / "fusion_oof_predictions_loso.csv", index=False)
    loco_prediction_frame.to_csv(RESULT_DIR / "fusion_oof_predictions.csv", index=False)
    fig, ax = plt.subplots(figsize=(6, 5))
    ax.scatter(y, prediction, color="#2563eb", alpha=0.8)
    ax.plot([0, 100], [0, 100], "k--", linewidth=1)
    ax.set(xlim=(0, 100), ylim=(0, 100), xlabel="Human overall rating (0–100)", ylabel="Leave-one-clip-out prediction (0–100)", title="Fusion model: held-out predictions vs human scores")
    ax.grid(alpha=0.2)
    fig.tight_layout()
    fig.savefig(PLOT_PATH, dpi=160)
    plt.close(fig)
    frame_with_predictions = frame.copy()
    frame_with_predictions["live_prediction_loso"] = loso_prediction_frame[winner].to_numpy(dtype=float)
    frame_with_predictions["live_prediction_loco"] = prediction
    if "intended_style" in frame:
        styles = frame["intended_style"].astype(str).str.lower()
        style_results = frame.assign(
            intended_style=styles,
            human_mean_1_to_5=frame["overall_rating_1_to_5"],
            prediction_mean_1_to_5=frame_with_predictions["live_prediction_loso"] / 20.0,
        ).groupby("intended_style", as_index=False).agg(
            n=("clip_id", "count"),
            human_mean_1_to_5=("human_mean_1_to_5", "mean"),
            prediction_mean_1_to_5=("prediction_mean_1_to_5", "mean"),
        )
        wanted_styles = ["calm", "energetic", "rushed", "hesitant", "monotone", "vague"]
        style_results = (
            style_results.set_index("intended_style")
            .reindex(wanted_styles)
            .rename_axis("intended_style")
            .reset_index()
        )
        style_results["n"] = style_results["n"].fillna(0).astype(int)
        style_results.to_csv(RESULT_DIR / "fusion_style_means.csv", index=False)
        print("Mean human rating and LOSO model prediction by style (1-5 scale):")
        print(style_results.to_string(index=False, float_format=lambda value: f"{value:.3f}"))
    else:
        print("Style means unavailable: rating_key_PRIVATE.csv has no intended_style field.")
    print(f"Selected live simple model by LOSO MAE: {winner}")
    print(f"Selected model coefficients: {final['coefficients']}")
    return results, frame_with_predictions


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions-json", type=Path, default=None)
    parser.add_argument("--force-features", action="store_true", help="recompute all audio features instead of resuming the cache")
    args = parser.parse_args()
    started = time.perf_counter()
    ratings = _read_ratings()
    ratings[[
        "clip_id", "fluency_a", "vocal_delivery_a", "overall_a", "fluency_b",
        "vocal_delivery_b", "overall_b_normalized", "overall_rating_1_to_5",
        "rating_count", "target_0_to_100", "rating_note", "intended_style",
    ]].to_csv(MERGED_RATINGS, index=False)
    enriched = extract_features(ratings, _questions(args.questions_json), force=args.force_features)
    results, _ = build_artifacts(enriched)
    print(f"Ratings merged: {len(ratings)} clips; rating sources: {int((ratings['rating_count'] == 2).sum())} with two, {int((ratings['rating_count'] == 1).sum())} with one")
    print(f"B overall cells normalized as three-item averages: {int(ratings['rating_note'].str.contains('B three-item average').sum())}")
    print(results.to_string(index=False, float_format=lambda value: f"{value:.3f}"))
    print(f"Saved live delivery model: {ROOT / 'models' / 'delivery_simple.joblib'}")
    print(f"Saved exploratory Ridge model: {MODEL_PATH}")
    print(f"Saved table: {RESULTS_CSV}")
    print(f"Saved style means: {RESULT_DIR / 'fusion_style_means.csv'}")
    print(f"Saved scatter: {PLOT_PATH}")
    print(f"Total elapsed: {time.perf_counter() - started:.1f} sec")


if __name__ == "__main__":
    main()
