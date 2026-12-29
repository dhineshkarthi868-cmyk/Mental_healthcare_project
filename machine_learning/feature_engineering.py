from datetime import date, timedelta
from typing import Any, Sequence

import numpy as np
import pandas as pd


FEATURE_COLUMNS = (
    "previous_mood",
    "mood_two_days_prior",
    "mood_mean_7_days",
    "mood_trend_7_days",
    "mood_std_7_days",
    "previous_sleep_hours",
    "sleep_mean_7_days",
    "previous_work_hours",
    "previous_social_hours",
    "target_weekday",
)

_METRICS = {
    "mood_rating": "mood",
    "sleep_hours": "sleep",
    "work_hours": "work",
    "social_hours": "social",
}


def _features_for_target(
    target_date: date,
    history: Sequence[dict[str, Any]],
) -> dict[str, float | None]:
    previous = {record["date"]: record for record in history if record["date"] < target_date}
    prior_date = target_date - timedelta(days=1)
    prior_record = previous.get(prior_date)
    prior_mood = (
        prior_record["mood_rating"]
        if prior_record is not None and prior_record["mood_rating"] is not None
        else None
    )

    trailing = [
        record
        for record in history
        if target_date - timedelta(days=7) <= record["date"] < target_date
    ]
    mood_values = [
        float(record["mood_rating"])
        for record in trailing
        if record["mood_rating"] is not None
    ]
    sleep_values = [
        float(record["sleep_hours"])
        for record in trailing
        if record["sleep_hours"] is not None
    ]

    trend = None
    if len(mood_values) >= 4:
        trend = float(np.polyfit(np.arange(len(mood_values), dtype=float), mood_values, 1)[0])

    return {
        "previous_mood": (
            float(prior_mood) if prior_mood is not None else None
        ),
        "mood_two_days_prior": (
            float(previous[target_date - timedelta(days=2)]["mood_rating"])
            if (
                target_date - timedelta(days=2) in previous
                and previous[target_date - timedelta(days=2)]["mood_rating"] is not None
            )
            else None
        ),
        "mood_mean_7_days": float(np.mean(mood_values)) if len(mood_values) >= 3 else None,
        "mood_trend_7_days": trend,
        "mood_std_7_days": (
            float(np.std(mood_values, ddof=1)) if len(mood_values) >= 3 else None
        ),
        "previous_sleep_hours": (
            float(prior_record["sleep_hours"])
            if prior_record is not None and prior_record["sleep_hours"] is not None
            else None
        ),
        "sleep_mean_7_days": float(np.mean(sleep_values)) if len(sleep_values) >= 3 else None,
        "previous_work_hours": (
            float(prior_record["work_hours"])
            if prior_record is not None and prior_record["work_hours"] is not None
            else None
        ),
        "previous_social_hours": (
            float(prior_record["social_hours"])
            if prior_record is not None and prior_record["social_hours"] is not None
            else None
        ),
        "target_weekday": float(target_date.weekday()),
    }


def build_supervised_examples(records: Sequence[dict[str, Any]]) -> pd.DataFrame:
    ordered = sorted(records, key=lambda record: record["date"])
    by_date = {record["date"]: record for record in ordered}
    examples: list[dict[str, Any]] = []

    for target in ordered:
        target_date = target["date"]
        previous_date = target_date - timedelta(days=1)
        if (
            previous_date not in by_date
            or by_date[previous_date]["mood_rating"] is None
            or target["mood_rating"] is None
        ):
            continue
        features = _features_for_target(target_date, ordered)
        examples.append(
            {
                "target_date": target_date,
                **features,
                "target": float(target["mood_rating"]),
            }
        )

    return pd.DataFrame(examples, columns=("target_date", *FEATURE_COLUMNS, "target"))


def build_next_day_features(
    records: Sequence[dict[str, Any]],
    target_date: date,
    required_columns: Sequence[str],
) -> pd.DataFrame | None:
    ordered = sorted(records, key=lambda record: record["date"])
    features = _features_for_target(target_date, ordered)
    if any(features.get(column) is None for column in required_columns):
        return None
    return pd.DataFrame([{column: features[column] for column in required_columns}])


def summarize_history(records: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    frame = pd.DataFrame(records)
    summary: dict[str, dict[str, Any]] = {}
    for source_field, label in _METRICS.items():
        if source_field not in frame:
            values = pd.Series(dtype=float)
        else:
            values = pd.to_numeric(frame[source_field], errors="coerce").dropna()
        summary[label] = {
            "count": int(values.count()),
            "mean": round(float(values.mean()), 3) if not values.empty else None,
            "minimum": float(values.min()) if not values.empty else None,
            "maximum": float(values.max()) if not values.empty else None,
            "standard_deviation": (
                round(float(values.std(ddof=1)), 3) if len(values) > 1 else None
            ),
        }
    return summary
