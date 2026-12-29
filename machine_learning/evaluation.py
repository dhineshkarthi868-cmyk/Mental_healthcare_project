from datetime import date
from math import ceil
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from machine_learning.feature_engineering import FEATURE_COLUMNS


MIN_TRAINING_EXAMPLES = 24
MIN_VALIDATION_EXAMPLES = 6
MIN_TOTAL_EXAMPLES = MIN_TRAINING_EXAMPLES + MIN_VALIDATION_EXAMPLES
MIN_RANDOM_FOREST_TRAINING_EXAMPLES = 120
MAX_ACCEPTED_MAE = 1.0
MIN_BASELINE_IMPROVEMENT = 0.10

_MODEL_NAMES = ("linear_regression", "ridge_regression", "random_forest_regression")


def _make_estimator(model_name: str):
    if model_name == "linear_regression":
        return make_pipeline(StandardScaler(), LinearRegression())
    if model_name == "ridge_regression":
        return make_pipeline(StandardScaler(), Ridge(alpha=1.0))
    if model_name == "random_forest_regression":
        return RandomForestRegressor(
            n_estimators=200,
            min_samples_leaf=3,
            random_state=42,
            n_jobs=1,
        )
    raise ValueError("Unsupported personalized model.")


def _metrics(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float | None]:
    return {
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(np.sqrt(mean_squared_error(actual, predicted))),
        "r2": float(r2_score(actual, predicted)) if len(actual) >= 2 else None,
    }


def _split_examples(
    examples: pd.DataFrame,
    validation_after: date | None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    ordered = examples.sort_values("target_date", kind="stable").reset_index(drop=True)
    if validation_after is not None:
        training_mask = ordered["target_date"].map(lambda value: value <= validation_after)
        return ordered.loc[training_mask].copy(), ordered.loc[~training_mask].copy()
    split_index = max(MIN_TRAINING_EXAMPLES, ceil(len(ordered) * 0.8))
    return ordered.iloc[:split_index].copy(), ordered.iloc[split_index:].copy()


def evaluate_models(
    examples: pd.DataFrame,
    validation_after: date | None = None,
) -> dict[str, Any]:
    if examples.empty:
        return {
            "status": "insufficient_consecutive_data",
            "message": "Consecutive next-day mood records are not available yet.",
            "baseline": None,
            "candidates": [],
        }

    training, validation = _split_examples(examples, validation_after)
    training_dates = training["target_date"]
    validation_dates = validation["target_date"]
    report: dict[str, Any] = {
        "status": "evaluated",
        "validation_strategy": (
            "later_records_after_previous_training"
            if validation_after is not None
            else "chronological_holdout"
        ),
        "training_examples": int(len(training)),
        "validation_examples": int(len(validation)),
        "training_target_through": (
            max(training_dates).isoformat() if not training_dates.empty else None
        ),
        "validation_target_from": (
            min(validation_dates).isoformat() if not validation_dates.empty else None
        ),
        "validation_target_through": (
            max(validation_dates).isoformat() if not validation_dates.empty else None
        ),
        "baseline": None,
        "candidates": [],
    }

    if (
        len(training) < MIN_TRAINING_EXAMPLES
        or len(validation) < MIN_VALIDATION_EXAMPLES
    ):
        report.update(
            status="insufficient_consecutive_data",
            message=(
                f"Evaluation needs at least {MIN_TRAINING_EXAMPLES} earlier examples "
                f"and {MIN_VALIDATION_EXAMPLES} later examples."
            ),
        )
        return report

    baseline_value = float(training["target"].mean())
    baseline_rows = validation["target"].to_numpy(dtype=float)
    baseline_metrics = _metrics(
        baseline_rows,
        np.full(len(baseline_rows), baseline_value, dtype=float),
    )
    report["baseline"] = {
        **baseline_metrics,
        "prediction_value": baseline_value,
        "validation_examples": int(len(validation)),
    }

    for model_name in _MODEL_NAMES:
        feature_columns = [
            column
            for column in FEATURE_COLUMNS
            if training[column].notna().all()
        ]
        training_complete = training.dropna(subset=feature_columns)
        validation_complete = validation.dropna(subset=feature_columns)

        candidate: dict[str, Any] = {
            "model_name": model_name,
            "feature_columns": feature_columns,
            "training_examples": int(len(training_complete)),
            "validation_examples": int(len(validation_complete)),
            "eligible": False,
            "metrics": None,
            "reason": None,
            "_estimator": None,
        }
        if model_name == "random_forest_regression" and len(training_complete) < MIN_RANDOM_FOREST_TRAINING_EXAMPLES:
            candidate.update(
                status="deferred_insufficient_data",
                reason=(
                    "Random Forest is deferred until at least "
                    f"{MIN_RANDOM_FOREST_TRAINING_EXAMPLES} complete training examples exist."
                ),
            )
            report["candidates"].append(candidate)
            continue
        if (
            len(training_complete) < MIN_TRAINING_EXAMPLES
            or len(validation_complete) < MIN_VALIDATION_EXAMPLES
        ):
            candidate.update(
                status="insufficient_complete_features",
                reason="There are not enough complete, non-imputed feature rows to evaluate this model.",
            )
            report["candidates"].append(candidate)
            continue

        estimator = _make_estimator(model_name)
        estimator.fit(
            training_complete[feature_columns],
            training_complete["target"].to_numpy(dtype=float),
        )
        actual = validation_complete["target"].to_numpy(dtype=float)
        predicted = np.asarray(
            estimator.predict(validation_complete[feature_columns]),
            dtype=float,
        )
        candidate_metrics = _metrics(actual, predicted)
        baseline_mae = mean_absolute_error(
            actual,
            np.full(len(actual), baseline_value, dtype=float),
        )
        improvement = (
            float((baseline_mae - candidate_metrics["mae"]) / baseline_mae)
            if baseline_mae > 0
            else None
        )
        candidate_metrics.update(
            baseline_mae=float(baseline_mae),
            baseline_improvement=improvement,
            validation_examples=int(len(actual)),
        )

        reasons = []
        if candidate_metrics["mae"] > MAX_ACCEPTED_MAE:
            reasons.append(f"MAE exceeds {MAX_ACCEPTED_MAE:.1f} mood points")
        if improvement is None or improvement < MIN_BASELINE_IMPROVEMENT:
            reasons.append(
                f"improvement over baseline is below {MIN_BASELINE_IMPROVEMENT:.0%}"
            )
        candidate.update(
            status="eligible" if not reasons else "rejected",
            eligible=not reasons,
            metrics=candidate_metrics,
            reason="; ".join(reasons) if reasons else None,
            _estimator=estimator,
        )
        report["candidates"].append(candidate)

    report["message"] = (
        "Chronological validation completed. No shuffled split or missing-value imputation was used."
    )
    return report


def fit_final_model(
    model_name: str,
    feature_columns: list[str],
    examples: pd.DataFrame,
):
    complete = examples.dropna(subset=feature_columns).sort_values(
        "target_date", kind="stable"
    )
    if len(complete) < MIN_TRAINING_EXAMPLES:
        raise ValueError("There are not enough complete records to fit the personalized model.")
    estimator = _make_estimator(model_name)
    estimator.fit(complete[feature_columns], complete["target"].to_numpy(dtype=float))
    return estimator, complete
