"""Fit relevance blend weights from human-labelled question/answer pairs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.linear_model import LinearRegression

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ml.features.text_similarity import encode_texts
from ml.features.relevance import WEIGHTS_PATH

ML_DIR = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ML_DIR / "data" / "relevance_labels.csv"


def _clean_pairs(frame: pd.DataFrame, split_name: str) -> pd.DataFrame:
    """Validate labeled text pairs without silently shifting a requested split."""
    required = {"question", "answer", "label"}
    if not required.issubset(frame.columns):
        raise ValueError(f"CSV must contain columns: {', '.join(sorted(required))}")
    original_count = len(frame)
    frame = frame.dropna(subset=["question", "answer", "label"]).copy()
    frame = frame.loc[
        frame["question"].astype(str).str.strip().ne("")
        & frame["answer"].astype(str).str.strip().ne("")
    ].copy()
    if len(frame) != original_count:
        raise ValueError(f"{split_name} has blank question, answer, or label rows")
    frame["label"] = pd.to_numeric(frame["label"], errors="raise")
    if not frame["label"].isin([0, 1, 2]).all():
        raise ValueError("Labels must be 0 (off topic), 1 (partly relevant), or 2 (relevant)")
    frame["label"] = frame["label"].astype(int)
    return frame


def _similarity_scores(frame: pd.DataFrame) -> np.ndarray:
    """Encode each question-answer pair together in CPU batches."""
    count = len(frame)
    texts = frame["question"].astype(str).tolist() + frame["answer"].astype(str).tolist()
    vectors = encode_texts(texts)
    similarities = np.clip(np.sum(vectors[:count] * vectors[count:], axis=1), -1.0, 1.0)
    return np.clip(similarities * 100.0, 0.0, 100.0)


def _off_topic_settings(scores: np.ndarray, labels: np.ndarray) -> tuple[float, float, float]:
    """Find a balanced threshold and a learned score cap from training rows."""
    unique = np.unique(scores)
    candidates = np.r_[0.0, (unique[:-1] + unique[1:]) / 2.0, 100.0]
    is_off_topic = labels == 0
    is_on_topic = ~is_off_topic
    if not is_off_topic.any() or not is_on_topic.any():
        raise ValueError("Training labels must include both off-topic (0) and on-topic (1 or 2) rows")
    measurements = []
    for threshold in candidates:
        off_recall = float(np.mean(scores[is_off_topic] < threshold))
        on_recall = float(np.mean(scores[is_on_topic] >= threshold))
        measurements.append(((off_recall + on_recall) / 2.0, float(threshold), off_recall, on_recall))
    best = max(measurements, key=lambda item: (item[0], item[2], -item[1]))
    cap = float(np.percentile(scores[is_off_topic], 90))
    return best[1], min(cap, best[1]), best[0]


def _spearman(labels: np.ndarray, scores: np.ndarray) -> float | None:
    """Compute Spearman when the data contain enough variation."""
    valid = np.isfinite(labels) & np.isfinite(scores)
    if valid.sum() < 2 or np.ptp(labels[valid]) == 0 or np.ptp(scores[valid]) == 0:
        return None
    return float(spearmanr(labels[valid], scores[valid]).statistic)


def _topic_scores(scores: np.ndarray, threshold: float, cap: float) -> np.ndarray:
    """Apply the learned no-rubric off-topic cap to semantic scores."""
    return np.where(scores < threshold, np.minimum(scores, cap), scores)


def fit_weights(
    input_path: Path,
    fit_rows: int | None = None,
    holdout_rows: int = 0,
) -> dict[str, Any]:
    """Fit on the first requested rows and optionally evaluate the final holdout."""
    raw_frame = pd.read_csv(input_path)
    required = {"question", "answer", "label"}
    if not required.issubset(raw_frame.columns):
        raise ValueError(f"CSV must contain columns: {', '.join(sorted(required))}")
    if holdout_rows < 0:
        raise ValueError("holdout_rows cannot be negative")
    if fit_rows is None:
        fit_rows = len(raw_frame) - holdout_rows
    if fit_rows < 1 or fit_rows + holdout_rows > len(raw_frame):
        raise ValueError("Requested fit and holdout row counts exceed the CSV")
    train_frame = raw_frame.iloc[:fit_rows].copy()
    test_frame = raw_frame.iloc[-holdout_rows:].copy() if holdout_rows else None
    frame = _clean_pairs(train_frame, "training split")
    if len(frame) < 10:
        raise ValueError(f"Need at least 10 labelled pairs; found {len(frame)}. Aim for about 40.")
    count = len(frame)
    similarity_score = _similarity_scores(frame)
    target = frame["label"].to_numpy(dtype=float) * 50.0
    off_threshold, off_cap, threshold_balanced_accuracy = _off_topic_settings(
        similarity_score, frame["label"].to_numpy(dtype=int)
    )
    train_topic_score = _topic_scores(similarity_score, off_threshold, off_cap)

    rubric = (pd.to_numeric(frame["rubric_score"], errors="coerce").to_numpy(dtype=float)
              if "rubric_score" in frame.columns else np.full(count, np.nan))
    if "rubric_score" in frame.columns and not np.isfinite(rubric).all():
        raise ValueError("Training rubric_score values are incomplete; score all requested rows first")
    if np.any((rubric[np.isfinite(rubric)] < 0.0) | (rubric[np.isfinite(rubric)] > 100.0)):
        raise ValueError("rubric_score values must be between 0 and 100")
    with_rubric = np.isfinite(rubric)
    if with_rubric.sum() >= 5:
        best_weight = 0.0
        best_mse = float("inf")
        for rubric_weight in np.linspace(0.0, 1.0, 101):
            prediction = (1.0 - rubric_weight) * similarity_score[with_rubric] + rubric_weight * rubric[with_rubric]
            mse = float(np.mean((prediction - target[with_rubric]) ** 2))
            if mse < best_mse:
                best_mse, best_weight = mse, float(rubric_weight)
        result: dict[str, float | int | str] = {
            "calibration_method": "grid search on rows with rubric_score",
            "similarity_weight": 1.0 - best_weight,
            "rubric_weight": best_weight,
            "similarity_scale": 1.0,
            "similarity_offset": 0.0,
            "calibration_rows": int(with_rubric.sum()),
            "training_rows": count,
            "training_mse": best_mse,
        }
    else:
        # With no per-answer rubric values, fit similarity's scale and offset
        # instead of inventing rubric scores or an unidentifiable blend weight.
        regressor = LinearRegression().fit(similarity_score.reshape(-1, 1), target)
        prediction = regressor.predict(similarity_score.reshape(-1, 1))
        result = {
            "calibration_method": "linear fit from semantic similarity to labelled relevance",
            "similarity_weight": 1.0,
            "rubric_weight": 0.0,
            "similarity_scale": float(regressor.coef_[0]),
            "similarity_offset": float(regressor.intercept_),
            "calibration_rows": count,
            "training_rows": count,
            "training_mse": float(np.mean((prediction - target) ** 2)),
        }

    train_rubric = (pd.to_numeric(frame["rubric_score"], errors="coerce").to_numpy(dtype=float)
                    if "rubric_score" in frame.columns else np.full(count, np.nan))
    train_prediction = np.clip(
        similarity_score * float(result["similarity_scale"])
        + float(result["similarity_offset"]), 0.0, 100.0,
    )
    train_rubric_mask = np.isfinite(train_rubric)
    if train_rubric_mask.any() and float(result["rubric_weight"]) > 0.0:
        train_prediction[train_rubric_mask] = (
            float(result["similarity_weight"]) * train_prediction[train_rubric_mask]
            + float(result["rubric_weight"]) * train_rubric[train_rubric_mask]
        ) / (float(result["similarity_weight"]) + float(result["rubric_weight"]))
    result["training_in_sample_mean_score_by_label"] = {
        str(label): (float(np.mean(train_prediction[frame["label"].to_numpy() == label]))
                    if np.any(frame["label"].to_numpy() == label) else None)
        for label in (0, 1, 2)
    }
    result["off_topic_similarity_threshold"] = off_threshold
    result["off_topic_score_cap"] = off_cap
    result["off_topic_threshold_balanced_accuracy"] = threshold_balanced_accuracy
    result["training_spearman"] = {
        "similarity_only": _spearman(frame["label"].to_numpy(dtype=float), train_topic_score),
        "rubric_only": _spearman(frame["label"].to_numpy(dtype=float), train_rubric),
        "blend": _spearman(frame["label"].to_numpy(dtype=float), train_prediction),
    }

    result["config_path"] = str(WEIGHTS_PATH)

    if test_frame is not None:
        test = _clean_pairs(test_frame, "holdout split")
        test_scores = _similarity_scores(test)
        test_topic_scores = _topic_scores(test_scores, off_threshold, off_cap)
        targets = test["label"].to_numpy(dtype=int)
        rubrics = (pd.to_numeric(test["rubric_score"], errors="coerce").to_numpy(dtype=float)
                   if "rubric_score" in test.columns else np.full(len(test), np.nan))
        if "rubric_score" in test.columns and not np.isfinite(rubrics).all():
            raise ValueError("Holdout rubric_score values are incomplete; score all requested rows first")
        if np.any((rubrics[np.isfinite(rubrics)] < 0.0) | (rubrics[np.isfinite(rubrics)] > 100.0)):
            raise ValueError("rubric_score values must be between 0 and 100")
        calibrated_semantic = np.clip(
            test_scores * float(result["similarity_scale"])
            + float(result["similarity_offset"]), 0.0, 100.0,
        )
        predictions = calibrated_semantic.copy()
        rubric_mask = np.isfinite(rubrics)
        if rubric_mask.any() and float(result["rubric_weight"]) > 0.0:
            w_sim = float(result["similarity_weight"])
            w_rubric = float(result["rubric_weight"])
            predictions[rubric_mask] = (
                w_sim * calibrated_semantic[rubric_mask] + w_rubric * rubrics[rubric_mask]
            ) / (w_sim + w_rubric)
        if len(np.unique(targets)) > 1 and np.ptp(predictions) > 0:
            rho = float(spearmanr(targets, predictions).statistic)
        else:
            rho = float("nan")
        mean_by_label = {
            str(label): (float(np.mean(predictions[targets == label]))
                         if np.any(targets == label) else None)
            for label in (0, 1, 2)
        }
        holdout = test[["question", "answer", "label"]].copy()
        holdout["similarity_only_score"] = test_topic_scores
        holdout["semantic_similarity_score"] = test_scores
        holdout["rubric_only_score"] = rubrics
        holdout["blend_score"] = predictions
        report_path = ML_DIR / "results" / "relevance_calibration_holdout.csv"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        holdout.to_csv(report_path, index=False)
        result["holdout"] = {
            "rows": len(test),
            "spearman_r": rho,
            "spearman_by_method": {
                "similarity_only": _spearman(targets.astype(float), test_topic_scores),
                "rubric_only": _spearman(targets.astype(float), rubrics),
                "blend": _spearman(targets.astype(float), predictions),
            },
            "mean_score_by_label": mean_by_label,
            "pairs": [
                {
                    "row_number": int(raw_frame.index.get_loc(index)) + 1,
                    "label": int(label),
                    "score": round(float(score), 2),
                    "semantic_similarity_score": round(float(sim), 2),
                    "question": str(question),
                    "answer": str(answer),
                }
                for index, label, score, sim, question, answer in zip(
                    test.index, targets, predictions, test_scores,
                    test["question"], test["answer"],
                )
            ],
            "report_path": str(report_path),
        }
        off_topic = predictions[targets == 0]
        genuine = predictions[targets > 0]
        pairwise_correct = int(np.sum(off_topic[:, None] < genuine[None, :])) if len(genuine) else 0
        result["holdout"]["ranking"] = {
            "off_topic_pairs_below_all_genuine_answers": int(np.sum(
                np.all(off_topic[:, None] < genuine[None, :], axis=1)
            )) if len(genuine) else 0,
            "off_topic_pairwise_comparisons_correct": pairwise_correct,
            "off_topic_pairwise_comparisons_total": int(len(off_topic) * len(genuine)),
            "off_topic_pairs": int(len(off_topic)),
            "genuine_answers": int(len(genuine)),
        }
        all_labels = np.concatenate([frame["label"].to_numpy(dtype=int), targets])
        all_scores = np.concatenate([train_prediction, predictions])
        result["all_rows_mean_score_by_label"] = {
            str(label): (float(np.mean(all_scores[all_labels == label]))
                         if np.any(all_labels == label) else None)
            for label in (0, 1, 2)
        }
        all_rubrics = np.concatenate([train_rubric, rubrics])
        all_similarities = np.concatenate([train_topic_score, test_topic_scores])
        result["all_rows_spearman"] = {
            "similarity_only": _spearman(all_labels.astype(float), all_similarities),
            "rubric_only": _spearman(all_labels.astype(float), all_rubrics),
            "blend": _spearman(all_labels.astype(float), all_scores),
        }
    config = json.loads(WEIGHTS_PATH.read_text(encoding="utf-8"))
    config["relevance"].update({key: result[key] for key in (
        "similarity_weight", "rubric_weight", "similarity_scale", "similarity_offset",
        "off_topic_similarity_threshold", "off_topic_score_cap",
    )})
    config["relevance"]["calibration_status"] = (
        f"fit on first {len(frame)} rows; evaluated on {holdout_rows} held-out rows"
        if test_frame is not None else f"fit on {len(frame)} labelled rows"
    )
    WEIGHTS_PATH.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return result


def fit_off_topic_cap(input_path: Path, fit_rows: int = 40) -> dict[str, float | int]:
    """Fit only the no-rubric topic-match threshold/cap, preserving blend weights."""
    frame = pd.read_csv(input_path)
    frame = _clean_pairs(frame.iloc[:fit_rows].copy(), "threshold training split")
    similarities = _similarity_scores(frame)
    threshold, cap, balanced_accuracy = _off_topic_settings(
        similarities, frame["label"].to_numpy(dtype=int)
    )
    config = json.loads(WEIGHTS_PATH.read_text(encoding="utf-8"))
    config["relevance"]["off_topic_similarity_threshold"] = threshold
    config["relevance"]["off_topic_score_cap"] = cap
    WEIGHTS_PATH.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    result: dict[str, float | int] = {
        "fit_rows": len(frame),
        "off_topic_similarity_threshold": threshold,
        "off_topic_score_cap": cap,
        "balanced_accuracy": balanced_accuracy,
    }
    print(json.dumps(result, indent=2))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels_csv", nargs="?", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--fit-rows", type=int, help="Fit on only the first N rows")
    parser.add_argument("--holdout-rows", type=int, default=0,
                        help="Evaluate the final N rows as a hard holdout")
    parser.add_argument("--threshold-only", action="store_true",
                        help="Fit the no-rubric off-topic threshold and cap, preserving blend weights")
    args = parser.parse_args()
    if not args.labels_csv.is_file():
        parser.error(f"Label CSV not found: {args.labels_csv}; copy relevance_labels_template.csv and fill about 40 rows")
    if args.threshold_only:
        fit_off_topic_cap(args.labels_csv, fit_rows=args.fit_rows or 40)
    else:
        fit_weights(args.labels_csv, fit_rows=args.fit_rows, holdout_rows=args.holdout_rows)


if __name__ == "__main__":
    main()
