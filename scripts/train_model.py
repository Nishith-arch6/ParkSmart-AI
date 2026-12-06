"""Training and evaluation pipeline for the ParkSmart AI demand prediction model."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import GridSearchCV, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from modules.config import DEFAULT_CONFIG_PATH, AppConfig, load_config  # noqa: E402
from modules.prediction import (  # noqa: E402
    DEMAND_CLASSES,
    FEATURE_COLUMNS,
    engineer_history_features,
    label_occupancy_rate,
)


def train_and_evaluate(
    config: AppConfig,
    test_fraction: float = 0.20,
    generate_plots: bool = True,
) -> dict[str, Any]:
    """Train Random Forest demand classifier with time-aware split and persist artifacts.

    Args:
        config: Validated application configuration.
        test_fraction: Fraction of most recent timestamps reserved for evaluation.
        generate_plots: Whether to save confusion matrix and feature-importance PNGs.

    Returns:
        Dictionary of evaluation metrics, feature importances, and artifact paths.
    """
    history_path = config.data.history_csv_path
    if not history_path.exists():
        raise FileNotFoundError(
            f"Historical occupancy CSV not found at {history_path}. "
            "Run `python data/generate_data.py` first."
        )

    raw_df = pd.read_csv(history_path)
    feat_df = engineer_history_features(raw_df)
    feat_df["demand_class"] = feat_df["occupancy_rate"].apply(
        lambda r: label_occupancy_rate(float(r), config.demand.thresholds)
    )

    # Time-aware split across global timeline to prevent future data leakage
    unique_times = np.sort(feat_df["timestamp_dt"].unique())
    split_idx = int(len(unique_times) * (1.0 - test_fraction))
    cutoff_ts = unique_times[split_idx]

    train_df = feat_df[feat_df["timestamp_dt"] < cutoff_ts].copy()
    test_df = feat_df[feat_df["timestamp_dt"] >= cutoff_ts].copy()

    x_train = train_df[list(FEATURE_COLUMNS)]
    y_train = train_df["demand_class"]
    x_test = test_df[list(FEATURE_COLUMNS)]
    y_test = test_df["demand_class"]

    numeric_features = [c for c in FEATURE_COLUMNS if c != "lot_id"]
    preprocessor = ColumnTransformer(
        transformers=[
            ("lot_ohe", OneHotEncoder(handle_unknown="ignore"), ["lot_id"]),
            ("num", "passthrough", numeric_features),
        ]
    )

    pipeline = Pipeline(
        steps=[
            ("preprocess", preprocessor),
            (
                "clf",
                RandomForestClassifier(
                    class_weight="balanced",
                    random_state=config.data.seed,
                    n_jobs=1,
                ),
            ),
        ]
    )

    param_grid = {
        "clf__n_estimators": [100, 150],
        "clf__max_depth": [10, 16],
        "clf__min_samples_leaf": [2, 5],
    }

    cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=config.data.seed)
    search = GridSearchCV(
        estimator=pipeline,
        param_grid=param_grid,
        cv=cv,
        scoring="f1_macro",
        n_jobs=1,
    )
    search.fit(x_train, y_train)
    best_model: Pipeline = search.best_estimator_

    y_pred = best_model.predict(x_test)
    acc = float(accuracy_score(y_test, y_pred))
    macro_f1 = float(f1_score(y_test, y_pred, average="macro", zero_division=0))

    # Majority-class baseline computed from training split
    majority_class = str(y_train.value_counts().idxmax())
    baseline_preds = np.full(len(y_test), majority_class)
    baseline_acc = float(accuracy_score(y_test, baseline_preds))
    baseline_f1 = float(f1_score(y_test, baseline_preds, average="macro", zero_division=0))

    cm = confusion_matrix(y_test, y_pred, labels=list(DEMAND_CLASSES))

    # Extract feature importances aligned with transformed feature names
    pre_step: ColumnTransformer = best_model.named_steps["preprocess"]
    rf_step: RandomForestClassifier = best_model.named_steps["clf"]
    feature_names = [str(name) for name in pre_step.get_feature_names_out()]
    importances = [float(val) for val in rf_step.feature_importances_]
    paired_importance = sorted(
        (
            (fname.replace("num__", "").replace("lot_ohe__", ""), round(imp, 4))
            for fname, imp in zip(feature_names, importances, strict=True)
        ),
        key=lambda item: item[1],
        reverse=True,
    )
    ranked_importance: list[dict[str, Any]] = [
        {"feature": fname, "importance": imp} for fname, imp in paired_importance
    ]

    # Persist model and metadata
    model_path = config.demand.model_path
    meta_path = config.demand.meta_path
    model_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.parent.mkdir(parents=True, exist_ok=True)

    joblib.dump(best_model, model_path)

    metadata: dict[str, Any] = {
        "model_version": "1.0.0",
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seed": config.data.seed,
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "best_params": search.best_params_,
        "cv_best_macro_f1": round(float(search.best_score_), 4),
        "metrics": {
            "accuracy": round(acc, 4),
            "macro_f1": round(macro_f1, 4),
            "baseline_majority_class": majority_class,
            "baseline_accuracy": round(baseline_acc, 4),
            "baseline_macro_f1": round(baseline_f1, 4),
        },
        "labels": list(DEMAND_CLASSES),
        "confusion_matrix": cm.tolist(),
        "features": list(FEATURE_COLUMNS),
        "top_features": ranked_importance[:10],
        "thresholds": {
            "low_max": config.demand.thresholds.low_max,
            "medium_max": config.demand.thresholds.medium_max,
        },
    }

    with meta_path.open("w", encoding="utf-8") as fh:
        json.dump(metadata, fh, indent=2)

    if generate_plots:
        _save_evaluation_plots(
            cm=cm,
            top_features=ranked_importance[:8],
            screenshots_dir=config.base_dir / "screenshots",
        )

    return metadata


def _save_evaluation_plots(
    *,
    cm: np.ndarray,
    top_features: list[dict[str, Any]],
    screenshots_dir: Path,
) -> None:
    """Save confusion matrix and feature-importance charts using matplotlib."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    screenshots_dir.mkdir(parents=True, exist_ok=True)

    # Confusion matrix plot
    fig, ax = plt.subplots(figsize=(5.5, 4.5))
    im = ax.imshow(cm, interpolation="nearest", cmap="Blues")
    fig.colorbar(im, ax=ax)
    ax.set(
        xticks=np.arange(len(DEMAND_CLASSES)),
        yticks=np.arange(len(DEMAND_CLASSES)),
        xticklabels=DEMAND_CLASSES,
        yticklabels=DEMAND_CLASSES,
        ylabel="Actual Demand",
        xlabel="Predicted Demand",
        title="ParkSmart AI Demand Confusion Matrix",
    )
    thresh = cm.max() / 2.0 if cm.size else 0.0
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(
                j,
                i,
                format(int(cm[i, j]), "d"),
                ha="center",
                va="center",
                color="white" if cm[i, j] > thresh else "black",
            )
    fig.tight_layout()
    fig.savefig(screenshots_dir / "confusion_matrix.png", dpi=150)
    plt.close(fig)

    # Feature importance plot
    fig, ax = plt.subplots(figsize=(6.5, 4.2))
    labels = [item["feature"] for item in reversed(top_features)]
    values = [item["importance"] for item in reversed(top_features)]
    ax.barh(labels, values, color="#1f77b4")
    ax.set_xlabel("Gini Importance")
    ax.set_title("Top Demand Prediction Features")
    fig.tight_layout()
    fig.savefig(screenshots_dir / "feature_importance.png", dpi=150)
    plt.close(fig)


def main() -> None:
    """CLI entry point to train and evaluate the demand prediction model."""
    parser = argparse.ArgumentParser(description="Train ParkSmart AI demand Random Forest model.")
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="Path to settings.yaml configuration file.",
    )
    parser.add_argument(
        "--no-plots",
        action="store_true",
        help="Skip saving confusion matrix and feature-importance PNG plots.",
    )
    args = parser.parse_args()
    cfg = load_config(args.config)
    meta = train_and_evaluate(cfg, generate_plots=not args.no_plots)
    metrics = meta["metrics"]
    print(f"Saved model to: {cfg.demand.model_path}")
    print(f"Saved metadata to: {cfg.demand.meta_path}")
    print(
        f"Test Accuracy: {metrics['accuracy']:.4f} "
        f"(Baseline: {metrics['baseline_accuracy']:.4f}) | "
        f"Macro F1: {metrics['macro_f1']:.4f} "
        f"(Baseline: {metrics['baseline_macro_f1']:.4f})"
    )


if __name__ == "__main__":
    main()
