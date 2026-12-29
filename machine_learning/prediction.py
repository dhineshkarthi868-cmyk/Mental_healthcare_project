import os
from datetime import date, timedelta
from decimal import Decimal
from math import isfinite
from typing import Any

from mysql.connector import Error

from machine_learning.feature_engineering import build_next_day_features
from machine_learning.model_manager import (
    ArtifactStore,
    _decode_metrics,
    _fetch_active,
)
from machine_learning.preprocessing import LEARNING_RECORDS_REQUIRED, fetch_user_history


_FEATURE_LABELS = {
    "previous_mood": "Previous-day mood",
    "mood_two_days_prior": "Mood two days earlier",
    "mood_mean_7_days": "Recent mood average",
    "mood_trend_7_days": "Recent mood trend",
    "mood_std_7_days": "Recent mood variation",
    "previous_sleep_hours": "Previous-day sleep",
    "sleep_mean_7_days": "Recent sleep average",
    "previous_work_hours": "Previous-day work/study",
    "previous_social_hours": "Previous-day social time",
    "target_weekday": "Target weekday",
}

PREDICTION_LIMITATIONS = (
    "This is an experimental wellness estimate, not a diagnosis or clinical assessment. "
    "It may be wrong and should not replace professional care."
)


def _no_prediction(status: str, message: str) -> dict[str, Any]:
    return {
        "available": False,
        "status": status,
        "message": message,
        "limitations": PREDICTION_LIMITATIONS,
    }


def predict_next_day(
    database: Any,
    user_id: int,
    artifact_directory: str | os.PathLike[str],
    secret_key: str,
) -> dict[str, Any]:
    history = fetch_user_history(database, user_id)
    if history.valid_mood_record_count < LEARNING_RECORDS_REQUIRED:
        return _no_prediction(
            "insufficient_learning_data",
            "At least 60 valid mood records are required before personalized predictions are considered.",
        )

    read_connection = database.connect()
    try:
        with read_connection.cursor(dictionary=True) as cursor:
            active = _fetch_active(cursor, user_id)
    except Error:
        read_connection.rollback()
        raise
    finally:
        if read_connection.is_connected():
            read_connection.close()
    if active is None:
        return _no_prediction(
            "no_qualified_model",
            "No personalized model has passed chronological validation for this account.",
        )

    artifact = ArtifactStore(artifact_directory).load(
        user_id,
        active.get("artifact_location"),
        active.get("artifact_signature"),
        secret_key,
    )
    today = date.today()
    today_record = next(
        (record for record in history.records if record["date"] == today),
        None,
    )
    if today_record is None or today_record["mood_rating"] is None:
        return _no_prediction(
            "missing_today_mood",
            "A valid mood check-in for today is needed to estimate tomorrow's mood.",
        )

    target_date = today + timedelta(days=1)
    feature_columns = artifact["feature_columns"]
    feature_row = build_next_day_features(history.records, target_date, feature_columns)
    if feature_row is None:
        return _no_prediction(
            "insufficient_recent_features",
            "Recent records do not contain all inputs used by this model. No values were imputed.",
        )

    raw_prediction = float(artifact["model"].predict(feature_row)[0])
    if not isfinite(raw_prediction):
        return _no_prediction(
            "invalid_model_output",
            "The personalized model returned an invalid estimate. No prediction was saved.",
        )
    bounded_prediction = min(5.0, max(1.0, raw_prediction))
    stored_prediction = Decimal(f"{bounded_prediction:.3f}")
    evaluation = _decode_metrics(active.get("evaluation_metrics"))
    evaluation_metrics = evaluation.get("metrics") or {}
    explanations = {
        _FEATURE_LABELS.get(column, column): float(feature_row.iloc[0][column])
        for column in feature_columns
    }

    connection = database.connect()
    try:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                SELECT model_id, predicted_mood
                FROM mood_predictions
                WHERE user_id = %s AND target_date = %s
                """,
                (user_id, target_date),
            )
            existing = cursor.fetchone()
            if (
                existing is None
                or existing["model_id"] != active["id"]
                or Decimal(str(existing["predicted_mood"])) != stored_prediction
            ):
                cursor.execute(
                    """
                    INSERT INTO mood_predictions
                        (user_id, target_date, predicted_mood, model_id)
                    VALUES (%s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        predicted_mood = VALUES(predicted_mood),
                        model_id = VALUES(model_id),
                        prediction_created_at = CURRENT_TIMESTAMP
                    """,
                    (user_id, target_date, stored_prediction, active["id"]),
                )
        connection.commit()
    except Error:
        connection.rollback()
        raise
    finally:
        if connection.is_connected():
            connection.close()

    return {
        "available": True,
        "status": "prediction_available",
        "predicted_mood": round(bounded_prediction, 2),
        "target_date": target_date.isoformat(),
        "model_name": active["model_name"],
        "model_version": active["model_version"],
        "evaluation": {
            "mae": evaluation_metrics.get("mae"),
            "rmse": evaluation_metrics.get("rmse"),
            "r2": evaluation_metrics.get("r2"),
            "validation_examples": evaluation_metrics.get("validation_examples"),
        },
        "uncertainty": {
            "measure": "chronological validation MAE",
            "mood_points": evaluation_metrics.get("mae"),
            "description": "Typical absolute validation error, not a confidence interval.",
        },
        "feature_explanations": explanations,
        "feature_explanation_note": "These are observed inputs used by the model, not causal influences.",
        "limitations": PREDICTION_LIMITATIONS,
    }


def get_prediction_history(database: Any, user_id: int) -> list[dict[str, Any]]:
    connection = database.connect()
    try:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                SELECT p.target_date, p.predicted_mood, p.prediction_created_at,
                       m.model_name, m.model_version
                FROM mood_predictions AS p
                LEFT JOIN personal_models AS m
                  ON m.id = p.model_id AND m.user_id = p.user_id
                WHERE p.user_id = %s
                ORDER BY p.target_date DESC, p.prediction_created_at DESC
                LIMIT 50
                """,
                (user_id,),
            )
            rows = cursor.fetchall()
    except Error:
        connection.rollback()
        raise
    finally:
        if connection.is_connected():
            connection.close()

    history = []
    for row in rows:
        target_date = row["target_date"]
        created_at = row["prediction_created_at"]
        history.append(
            {
                "target_date": target_date.isoformat() if hasattr(target_date, "isoformat") else target_date,
                "predicted_mood": float(row["predicted_mood"]),
                "prediction_created_at": (
                    created_at.isoformat() if hasattr(created_at, "isoformat") else created_at
                ),
                "model_name": row["model_name"],
                "model_version": row["model_version"],
            }
        )
    return history
