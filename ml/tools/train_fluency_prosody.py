"""Compare transparent baselines and regressors for SpeechOcean762 scores."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import warnings

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import pearsonr, spearmanr
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.decomposition import PCA
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor

ML_DIR = Path(__file__).resolve().parents[1]
FEATURE_PATH = ML_DIR / "results" / "features" / "speechocean762_features.csv"
EMBEDDING_PATH = ML_DIR / "results" / "embeddings" / "speechocean762_hubert_last4_mean.npy"
EMBEDDING_INDEX_PATH = ML_DIR / "results" / "embeddings" / "speechocean762_hubert_last4_mean_index.csv"
RESULTS_DIR = ML_DIR / "results" / "models"
MODEL_DIR = ML_DIR / "models"
TARGETS = {"fluency": "score_fluency", "prosody": "score_prosodic"}
HAND_FEATURES = [
    "wpm", "speech_ratio", "pause_ratio", "avg_pause_sec", "pitch_mean",
    "pitch_std", "energy_std", "jitter", "shimmer", "filler_rate", "repetition_rate",
]
VARIANTS = ("predict_mean", "heuristic", "ridge_hand", "xgboost_hand", "ridge_hand_hubert_pca64", "ridge_hubert")
RANDOM_STATE = 42
N_SPLITS = 5


def metric_values(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    """Return regression metrics; undefined correlations are represented by NaN."""
    actual = np.asarray(actual, dtype=np.float64)
    predicted = np.asarray(predicted, dtype=np.float64)
    mae = float(np.mean(np.abs(actual - predicted)))
    # Treat numerical noise around a constant prediction as constant to avoid
    # meaningless correlations and scipy warnings for the mean baseline.
    varies = np.ptp(predicted) > 1e-12 and np.ptp(actual) > 1e-12
    pearson = float(pearsonr(actual, predicted).statistic) if varies else float("nan")
    spearman = float(spearmanr(actual, predicted).statistic) if varies else float("nan")
    return {"mae": mae, "pearson": pearson, "spearman": spearman}


def heuristic_predictions(features: pd.DataFrame, target: str) -> np.ndarray:
    """Fixed hand-written 0–10 baseline; no coefficients are fitted to scores."""
    wpm = pd.to_numeric(features["wpm"], errors="coerce").fillna(0).to_numpy()
    pause = pd.to_numeric(features["pause_ratio"], errors="coerce").fillna(0).to_numpy()
    fillers = pd.to_numeric(features["filler_rate"], errors="coerce").fillna(0).to_numpy()
    if target == "fluency":
        score = 10.0 - 0.025 * np.abs(wpm - 135.0) - 8.0 * pause - 0.6 * fillers
    else:
        score = 10.0 - 0.035 * np.abs(wpm - 145.0) - 10.0 * np.abs(pause - 0.12) - 0.35 * fillers
    return np.clip(score, 0.0, 10.0)


def make_ridge_hand() -> Pipeline:
    """Ridge regressor over standardized, imputed handcrafted features."""
    return Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scale", StandardScaler()),
        ("ridge", Ridge(alpha=10.0)),
    ])


def make_xgboost_hand() -> Pipeline:
    """Moderate-depth XGBoost baseline over handcrafted features."""
    model = XGBRegressor(
        objective="reg:squarederror",
        n_estimators=300,
        max_depth=3,
        learning_rate=0.03,
        subsample=0.9,
        colsample_bytree=0.9,
        reg_lambda=2.0,
        random_state=RANDOM_STATE,
        n_jobs=4,
        tree_method="hist",
    )
    return Pipeline([("imputer", SimpleImputer(strategy="median")), ("xgboost", model)])


def make_ridge_hubert(all_columns: list[str], hubert_columns: list[str]) -> Pipeline:
    """Ridge with standardized handcrafted features and fold-fitted 64D PCA."""
    hand = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scale", StandardScaler()),
    ])
    hubert = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scale", StandardScaler()),
        ("pca", PCA(n_components=64, svd_solver="randomized", random_state=RANDOM_STATE)),
    ])
    features = ColumnTransformer(
        [("hand", hand, HAND_FEATURES), ("hubert_pca", hubert, hubert_columns)],
        remainder="drop",
        verbose_feature_names_out=False,
    )
    return Pipeline([("features", features), ("ridge", Ridge(alpha=10.0))])


def make_ridge_embeddings(hubert_columns: list[str]) -> Pipeline:
    """Ridge on HuBERT only, with all scaling learned inside each fold."""
    return Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scale", StandardScaler()),
        ("ridge", Ridge(alpha=10.0)),
    ])


def _load_inputs() -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Load feature rows and aligned embeddings while checking index integrity."""
    for path in (FEATURE_PATH, EMBEDDING_PATH, EMBEDDING_INDEX_PATH):
        if not path.is_file():
            raise FileNotFoundError(f"Required A4 artifact missing: {path}")
    table = pd.read_csv(FEATURE_PATH)
    index = pd.read_csv(EMBEDDING_INDEX_PATH)
    if table["row_id"].astype(str).tolist() != index["row_id"].astype(str).tolist():
        raise ValueError("HuBERT index order does not match the feature table row order")
    if not index["processed"].astype(str).str.lower().eq("true").all():
        raise ValueError("Some HuBERT index rows are not marked as processed")
    embeddings = np.load(EMBEDDING_PATH, mmap_mode="r")
    if embeddings.shape[0] != len(table) or embeddings.shape[1] != 768:
        raise ValueError(f"Unexpected HuBERT array shape: {embeddings.shape}")
    hubert_columns = [f"hubert_{i:03d}" for i in range(embeddings.shape[1])]
    hubert_frame = pd.DataFrame(embeddings, columns=hubert_columns)
    combined = pd.concat([table.reset_index(drop=True), hubert_frame], axis=1)
    return table, combined, hubert_columns


def run() -> pd.DataFrame:
    """Run speaker-grouped CV, official test evaluation, and save artifacts."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    table, combined, hubert_columns = _load_inputs()
    train_mask = table["split"].astype(str).str.lower().eq("train")
    test_mask = table["split"].astype(str).str.lower().eq("test")
    if not train_mask.any() or not test_mask.any():
        raise ValueError("Expected nonempty official train and test splits")

    y_train_all = table.loc[train_mask]
    y_test_all = table.loc[test_mask]
    train_features = combined.loc[train_mask].reset_index(drop=True)
    test_features = combined.loc[test_mask].reset_index(drop=True)
    groups = y_train_all["speaker_id"].astype(str).to_numpy()
    unique_groups = np.unique(groups)
    if len(unique_groups) < N_SPLITS:
        raise ValueError(f"Need at least {N_SPLITS} training speakers for GroupKFold")
    cv = GroupKFold(n_splits=N_SPLITS)

    hand_train = train_features[HAND_FEATURES]
    hand_test = test_features[HAND_FEATURES]
    hubert_train = train_features[HAND_FEATURES + hubert_columns]
    hubert_test = test_features[HAND_FEATURES + hubert_columns]
    model_builders = {
        "ridge_hand": lambda: make_ridge_hand(),
        "xgboost_hand": lambda: make_xgboost_hand(),
        "ridge_hand_hubert_pca64": lambda: make_ridge_hubert(HAND_FEATURES + hubert_columns, hubert_columns),
        "ridge_hubert": lambda: make_ridge_embeddings(hubert_columns),
    }
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    records: list[dict[str, object]] = []
    best_models: dict[str, dict[str, object]] = {}
    best_test_predictions: dict[str, tuple[np.ndarray, np.ndarray]] = {}

    for target, target_column in TARGETS.items():
        y_train = y_train_all[target_column].astype(float).to_numpy()
        y_test = y_test_all[target_column].astype(float).to_numpy()
        cv_splits = list(cv.split(hand_train, y_train, groups))
        cv_predictions: dict[str, np.ndarray] = {
            "heuristic": np.full(len(y_train), np.nan, dtype=float),
            "predict_mean": np.full(len(y_train), np.nan, dtype=float),
        }
        # The fixed heuristic has no fitted state, but predictions are still
        # assigned fold by fold so reported CV metrics use the same speaker groups.
        for train_idx, valid_idx in cv_splits:
            cv_predictions["predict_mean"][valid_idx] = float(np.mean(y_train[train_idx]))
            cv_predictions["heuristic"][valid_idx] = heuristic_predictions(
                hand_train.iloc[valid_idx], target
            )
        test_predictions: dict[str, np.ndarray] = {
            "heuristic": heuristic_predictions(hand_test, target),
            "predict_mean": np.full(len(y_test), float(np.mean(y_train))),
        }

        for variant, builder in model_builders.items():
            estimator = builder()
            if variant == "ridge_hand_hubert_pca64":
                X_train, X_test = hubert_train, hubert_test
            elif variant == "ridge_hubert":
                X_train, X_test = train_features[hubert_columns], test_features[hubert_columns]
            else:
                X_train, X_test = hand_train, hand_test
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=UserWarning, module="xgboost")
                cv_pred = cross_val_predict(
                    estimator, X_train, y_train, cv=cv_splits, method="predict", n_jobs=1,
                )
            fitted = clone(estimator).fit(X_train, y_train)
            cv_predictions[variant] = cv_pred
            test_predictions[variant] = fitted.predict(X_test)
            best_models.setdefault(target, {})[variant] = fitted

        for variant in VARIANTS:
            cv_metrics = metric_values(y_train, cv_predictions[variant])
            test_metrics = metric_values(y_test, test_predictions[variant])
            records.append({
                "run_id": run_id,
                "dataset": "speechocean762",
                "target": target,
                "variant": variant,
                "cv_scheme": f"{N_SPLITS}-fold GroupKFold by speaker_id",
                "train_rows": len(y_train),
                "train_speakers": len(unique_groups),
                "test_rows": len(y_test),
                "score_scale": "0-10 (native dataset scale)",
                "cv_mae": cv_metrics["mae"],
                "cv_pearson": cv_metrics["pearson"],
                "cv_spearman": cv_metrics["spearman"],
                "test_mae": test_metrics["mae"],
                "test_pearson": test_metrics["pearson"],
                "test_spearman": test_metrics["spearman"],
                "comment": {
                    "heuristic": "Fixed formula using WPM, pause_ratio and filler_rate; no score fitting.",
                    "ridge_hand": "Median imputation, standard scaling, Ridge alpha=10 on handcrafted audio features.",
                    "xgboost_hand": "XGBoost 300 trees, depth 3, learning_rate 0.03 on handcrafted audio features.",
                    "ridge_hand_hubert_pca64": "Ridge alpha=10; fold-fitted standardization and PCA(64) for HuBERT, plus standardized handcrafted features.",
                    "ridge_hubert": "Ridge alpha=10 on standardized HuBERT embeddings only; no handcrafted features.",
                    "predict_mean": "Training-fold target mean for CV and full training target mean for test; intercept-only reference.",
                }[variant],
            })

        # Select by grouped training CV only; the official test split stays a final report.
        target_rows = [row for row in records if row["target"] == target]
        winner = min(target_rows, key=lambda row: float(row["cv_mae"]))
        winning_variant = str(winner["variant"])
        winner_estimator = best_models[target].get(winning_variant)
        # Keep a low-compute inference option available even when HuBERT wins.
        joblib.dump(best_models[target]["ridge_hand"], MODEL_DIR / f"{target}_handcrafted_ridge.joblib")
        if winner_estimator is None:  # The non-fitted heuristic is a report baseline only.
            winner_estimator = None
        best_models[target] = {
            "target": target,
            "target_column": target_column,
            "best_variant_by_grouped_cv_mae": winning_variant,
            "estimator": winner_estimator,
            "score_scale": "0-10",
            "handcrafted_features": HAND_FEATURES,
            "hubert_pca_components": 64 if winning_variant == "ridge_hand_hubert_pca64" else None,
            "split_policy": "Official SpeechOcean762 train/test; five-fold speaker GroupKFold on train only",
            "comment": winner["comment"],
        }
        best_test_predictions[target] = (y_test, test_predictions[winning_variant])

    comparison = pd.DataFrame.from_records(records)
    comparison_path = RESULTS_DIR / "fluency_prosody_comparison.csv"
    comparison.to_csv(comparison_path, index=False)

    experiments_path = ML_DIR / "results" / "experiments.csv"
    experiments_path.parent.mkdir(parents=True, exist_ok=True)
    has_experiments = experiments_path.is_file() and experiments_path.stat().st_size > 0
    comparison.to_csv(experiments_path, mode="a", header=not has_experiments, index=False)

    for target in TARGETS:
        model_path = MODEL_DIR / f"{target}_best.joblib"
        joblib.dump(best_models[target], model_path)

    figure, axes = plt.subplots(1, 2, figsize=(11, 5), constrained_layout=True)
    for axis, target in zip(axes, TARGETS):
        actual, predicted = best_test_predictions[target]
        target_row = next(row for row in records if row["target"] == target and
                          row["variant"] == best_models[target]["best_variant_by_grouped_cv_mae"])
        axis.scatter(actual, predicted, s=12, alpha=0.45, edgecolors="none")
        axis.plot([0, 10], [0, 10], color="black", linestyle="--", linewidth=1)
        axis.set(xlim=(0, 10), ylim=(0, 10), xlabel="True score", ylabel="Predicted score",
                 title=f"{target.title()} — {target_row['variant']}\nTest MAE {target_row['test_mae']:.3f}")
        axis.grid(alpha=0.2)
    plot_path = RESULTS_DIR / "fluency_prosody_scatter.png"
    figure.savefig(plot_path, dpi=160)
    plt.close(figure)

    print(f"Official split: {len(y_train_all):,} train rows / {len(y_test_all):,} test rows; {len(unique_groups)} train speakers")
    print("Comparison (CV metrics are speaker-grouped on training rows; test metrics use official test rows):")
    print(comparison[["target", "variant", "cv_mae", "cv_pearson", "cv_spearman", "test_mae", "test_pearson", "test_spearman"]].to_string(index=False, float_format=lambda value: f"{value:.4f}"))
    for target in TARGETS:
        selected = best_models[target]["best_variant_by_grouped_cv_mae"]
        winner_row = next(row for row in records if row["target"] == target and row["variant"] == selected)
        heuristic_row = next(row for row in records if row["target"] == target and row["variant"] == "heuristic")
        beats = float(winner_row["test_mae"]) < float(heuristic_row["test_mae"])
        print(f"{target}: CV-selected={selected}; beats heuristic on official test MAE={beats} ({winner_row['test_mae']:.4f} vs {heuristic_row['test_mae']:.4f})")
    print(f"Comparison table: {comparison_path}")
    print(f"Experiments log appended: {experiments_path}")
    print(f"Scatter plot: {plot_path}")
    print(f"Best models: {MODEL_DIR / 'fluency_best.joblib'}, {MODEL_DIR / 'prosody_best.joblib'}")
    return comparison


if __name__ == "__main__":
    run()
