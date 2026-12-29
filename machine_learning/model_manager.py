import hashlib
import hmac
import json
import os
from datetime import date
from pathlib import Path
from typing import Any
from uuid import uuid4

import joblib
import numpy as np
import pandas as pd
from mysql.connector import Error

from machine_learning.evaluation import (
    fit_final_model,
)
from machine_learning.preprocessing import fetch_user_history
from machine_learning.training import build_learning_status, evaluate_personal_model


class ModelArtifactError(Exception):
    """Raised when a personalized model artifact is missing or invalid."""


class ModelConflictError(Exception):
    """Raised when another training request changed the user's active model."""


class ArtifactStore:
    def __init__(self, directory: str | os.PathLike[str]):
        self.directory = Path(directory).expanduser().resolve()
        public_directory = (Path(__file__).resolve().parent.parent / "static").resolve()
        if self.directory == public_directory or public_directory in self.directory.parents:
            raise ModelArtifactError("Model artifacts must be stored outside the public static directory.")

    def _user_directory(self, user_id: int) -> Path:
        if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
            raise ModelArtifactError("Invalid model owner.")
        directory = (self.directory / f"user_{user_id}").resolve()
        if directory == self.directory or self.directory not in directory.parents:
            raise ModelArtifactError("Model artifact path is outside the private storage directory.")
        return directory

    @staticmethod
    def _signature(path: Path, secret_key: str) -> str:
        if not secret_key:
            raise ModelArtifactError("A server signing key is required for model artifacts.")
        digest = hmac.new(secret_key.encode("utf-8"), digestmod=hashlib.sha256)
        with path.open("rb") as artifact:
            for chunk in iter(lambda: artifact.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def save(
        self,
        user_id: int,
        model_id: int,
        bundle: dict[str, Any],
        secret_key: str,
    ) -> tuple[str, str]:
        user_directory = self._user_directory(user_id)
        user_directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        final_path = user_directory / f"model_{model_id}.joblib"
        temporary_path = user_directory / f".{uuid4().hex}.tmp"
        try:
            joblib.dump(bundle, temporary_path, compress=3)
            os.chmod(temporary_path, 0o600)
            os.replace(temporary_path, final_path)
            signature = self._signature(final_path, secret_key)
        except (OSError, TypeError, ValueError) as exc:
            temporary_path.unlink(missing_ok=True)
            final_path.unlink(missing_ok=True)
            raise ModelArtifactError("Could not securely save the personalized model.") from exc
        return final_path.relative_to(self.directory).as_posix(), signature

    def load(
        self,
        user_id: int,
        location: str | None,
        signature: str | None,
        secret_key: str,
    ) -> dict[str, Any]:
        if not location or not signature:
            raise ModelArtifactError("The active personalized model has no protected artifact.")
        user_directory = self._user_directory(user_id)
        relative = Path(location)
        if relative.is_absolute() or len(relative.parts) != 2:
            raise ModelArtifactError("Invalid personalized model artifact location.")
        if relative.parts[0] != f"user_{user_id}" or not relative.name.startswith("model_"):
            raise ModelArtifactError("Personalized model ownership could not be verified.")
        path = (self.directory / relative).resolve()
        if path.parent != user_directory or not path.is_file():
            raise ModelArtifactError("The personalized model artifact is unavailable.")
        actual_signature = self._signature(path, secret_key)
        if not hmac.compare_digest(actual_signature, signature):
            raise ModelArtifactError("The personalized model artifact failed integrity verification.")
        bundle = joblib.load(path)
        if not isinstance(bundle, dict) or not {"model", "feature_columns", "model_name"} <= bundle.keys():
            raise ModelArtifactError("The personalized model artifact has an invalid format.")
        return bundle

    def delete(self, location: str | None, user_id: int) -> None:
        if not location:
            return
        user_directory = self._user_directory(user_id)
        relative = Path(location)
        if relative.is_absolute() or len(relative.parts) != 2:
            return
        path = (self.directory / relative).resolve()
        if relative.parts[0] == f"user_{user_id}" and path.parent == user_directory:
            path.unlink(missing_ok=True)


def _decode_metrics(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ModelArtifactError("Stored model evaluation metadata is invalid.") from exc
        if isinstance(parsed, dict):
            return parsed
        raise ModelArtifactError("Stored model evaluation metadata has an invalid format.")
    if value is not None:
        raise ModelArtifactError("Stored model evaluation metadata has an invalid format.")
    return {}


def _model_summary(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    trained_at = row.get("trained_at")
    return {
        "id": int(row["id"]),
        "model_name": row["model_name"],
        "model_version": row["model_version"],
        "training_records": int(row["training_records"]),
        "model_status": row["model_status"],
        "trained_at": trained_at.isoformat() if hasattr(trained_at, "isoformat") else trained_at,
        "evaluation_metrics": _decode_metrics(row.get("evaluation_metrics")),
    }


def _fetch_active(cursor: Any, user_id: int) -> dict[str, Any] | None:
    cursor.execute(
        """
        SELECT id, user_id, model_name, model_version, training_records,
               evaluation_metrics, trained_at, artifact_location, artifact_signature,
               model_status
        FROM personal_models
        WHERE user_id = %s AND is_active = TRUE AND model_status = 'active'
        ORDER BY trained_at DESC, id DESC
        LIMIT 1
        """,
        (user_id,),
    )
    return cursor.fetchone()


def _fetch_latest(cursor: Any, user_id: int) -> dict[str, Any] | None:
    cursor.execute(
        """
        SELECT id, model_name, model_version, training_records,
               evaluation_metrics, trained_at, model_status
        FROM personal_models
        WHERE user_id = %s
        ORDER BY trained_at DESC, id DESC
        LIMIT 1
        """,
        (user_id,),
    )
    return cursor.fetchone()


def get_learning_status(database: Any, user_id: int) -> dict[str, Any]:
    history = fetch_user_history(database, user_id)
    return build_learning_status(history)


def get_model_status(database: Any, user_id: int) -> dict[str, Any]:
    connection = database.connect()
    try:
        with connection.cursor(dictionary=True) as cursor:
            active = _fetch_active(cursor, user_id)
            latest = _fetch_latest(cursor, user_id)
    except Error:
        connection.rollback()
        raise
    finally:
        if connection.is_connected():
            connection.close()
    return {
        "active": _model_summary(active),
        "latest_training": _model_summary(latest),
        "status": "active" if active else (
            latest.get("model_status") if latest else "not_trained"
        ),
    }


def get_latest_evaluation(database: Any, user_id: int) -> dict[str, Any]:
    connection = database.connect()
    try:
        with connection.cursor(dictionary=True) as cursor:
            row = _fetch_latest(cursor, user_id)
    except Error:
        connection.rollback()
        raise
    finally:
        if connection.is_connected():
            connection.close()
    return {
        "status": row.get("model_status") if row else "not_evaluated",
        "model": _model_summary(row),
    }


def _training_through(metrics: dict[str, Any]) -> date | None:
    value = metrics.get("training_through")
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ModelArtifactError("The active model has invalid chronological metadata.") from exc


def _candidate_output(candidate: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in candidate.items()
        if not key.startswith("_")
    }


def _compare_with_active(
    candidate: dict[str, Any],
    incumbent: dict[str, Any],
    examples: pd.DataFrame,
    trained_through: date,
) -> dict[str, Any] | None:
    candidate_features = candidate["feature_columns"]
    incumbent_features = incumbent["feature_columns"]
    validation = examples[
        examples["target_date"].map(lambda value: value > trained_through)
    ].dropna(subset=list(dict.fromkeys(candidate_features + incumbent_features)))
    if len(validation) < 6:
        return None
    actual = validation["target"].to_numpy(dtype=float)
    candidate_prediction = np.asarray(
        candidate["_estimator"].predict(validation[candidate_features]),
        dtype=float,
    )
    incumbent_prediction = np.asarray(
        incumbent["model"].predict(validation[incumbent_features]),
        dtype=float,
    )
    return {
        "validation_examples": int(len(validation)),
        "new_model_mae": float(np.mean(np.abs(actual - candidate_prediction))),
        "active_model_mae": float(np.mean(np.abs(actual - incumbent_prediction))),
        "improved": bool(
            np.mean(np.abs(actual - candidate_prediction))
            < np.mean(np.abs(actual - incumbent_prediction))
        ),
    }


def _persist_evaluations(
    database: Any,
    user_id: int,
    history_count: int,
    report: dict[str, Any],
    examples: pd.DataFrame,
    selected: dict[str, Any] | None,
    artifact_store: ArtifactStore,
    secret_key: str,
    expected_active_id: int | None,
) -> dict[str, Any] | None:
    final_model = None
    final_features: list[str] | None = None
    training_through = None
    if selected is not None:
        final_features = selected["feature_columns"]
        final_model, complete = fit_final_model(
            selected["model_name"],
            final_features,
            examples,
        )
        training_through = max(complete["target_date"]).isoformat()

    saved_locations: list[tuple[int, str]] = []
    connection = database.connect()
    active_summary = None
    try:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute("SELECT id FROM users WHERE id = %s FOR UPDATE", (user_id,))
            if cursor.fetchone() is None:
                raise ModelConflictError("The model owner no longer exists.")
            current_active = _fetch_active(cursor, user_id)
            current_active_id = int(current_active["id"]) if current_active else None
            if current_active_id != expected_active_id:
                raise ModelConflictError(
                    "The active model changed during training; retry against the latest version."
                )
            if selected is not None:
                cursor.execute(
                    """
                    UPDATE personal_models
                    SET is_active = FALSE, model_status = 'superseded'
                    WHERE user_id = %s AND is_active = TRUE AND model_status = 'active'
                    """,
                    (user_id,),
                )

            for candidate in report.get("candidates", []):
                if candidate["status"] == "deferred_insufficient_data":
                    continue
                is_selected = candidate is selected
                status = "active" if is_selected else "rejected"
                candidate_metrics = {
                    "model_name": candidate["model_name"],
                    "status": candidate["status"] if is_selected else "rejected",
                    "reason": candidate.get("reason") or (
                        None if is_selected else "Another candidate was selected or this candidate did not pass activation checks."
                    ),
                    "metrics": candidate.get("metrics"),
                    "feature_columns": candidate.get("feature_columns", []),
                    "training_examples": candidate.get("training_examples", 0),
                    "validation_examples": candidate.get("validation_examples", 0),
                    "baseline": report.get("baseline"),
                    "validation_strategy": report.get("validation_strategy"),
                    "validation_target_from": report.get("validation_target_from"),
                    "validation_target_through": report.get("validation_target_through"),
                    "training_through": training_through if is_selected else None,
                    "limits": report.get("minimums"),
                    "learning_records": history_count,
                    "consecutive_examples": report.get("consecutive_examples", 0),
                    "incumbent_comparison": candidate.get("incumbent_comparison"),
                }
                cursor.execute(
                    """
                    INSERT INTO personal_models
                        (user_id, model_name, model_version, training_records,
                         evaluation_metrics, artifact_location, artifact_signature,
                         model_status, is_active)
                    VALUES (%s, %s, %s, %s, %s, NULL, NULL, %s, FALSE)
                    """,
                    (
                        user_id,
                        candidate["model_name"],
                        "pending",
                        history_count,
                        json.dumps(candidate_metrics, allow_nan=False),
                        status,
                    ),
                )
                model_id = int(cursor.lastrowid)
                model_version = f"v{model_id}"
                cursor.execute(
                    "UPDATE personal_models SET model_version = %s WHERE id = %s AND user_id = %s",
                    (model_version, model_id, user_id),
                )
                if is_selected:
                    bundle = {
                        "model": final_model,
                        "feature_columns": final_features,
                        "model_name": candidate["model_name"],
                        "model_version": model_version,
                        "evaluation_metrics": candidate_metrics,
                        "training_through": training_through,
                    }
                    location, signature = artifact_store.save(
                        user_id,
                        model_id,
                        bundle,
                        secret_key,
                    )
                    saved_locations.append((user_id, location))
                    cursor.execute(
                        """
                        UPDATE personal_models
                        SET artifact_location = %s, artifact_signature = %s,
                            model_status = 'active', is_active = TRUE
                        WHERE id = %s AND user_id = %s
                        """,
                        (location, signature, model_id, user_id),
                    )
                    active_summary = {
                        "id": model_id,
                        "model_name": candidate["model_name"],
                        "model_version": model_version,
                        "model_status": "active",
                        "training_records": history_count,
                        "trained_at": None,
                        "evaluation_metrics": candidate_metrics,
                    }
        connection.commit()
    except (Error, ModelArtifactError, ModelConflictError, ValueError, OSError, TypeError):
        connection.rollback()
        for owner_id, location in saved_locations:
            artifact_store.delete(location, owner_id)
        raise
    finally:
        if connection.is_connected():
            connection.close()
    return active_summary


def train_for_user(
    database: Any,
    user_id: int,
    artifact_directory: str | os.PathLike[str],
    secret_key: str,
) -> dict[str, Any]:
    history = fetch_user_history(database, user_id)
    artifact_store = ArtifactStore(artifact_directory)

    read_connection = database.connect()
    try:
        with read_connection.cursor(dictionary=True) as cursor:
            active = _fetch_active(cursor, user_id)
            latest = _fetch_latest(cursor, user_id)
    except Error:
        read_connection.rollback()
        raise
    finally:
        if read_connection.is_connected():
            read_connection.close()

    if active is None and latest is not None:
        latest_metrics = _decode_metrics(latest.get("evaluation_metrics"))
        previous_records = int(latest_metrics.get("learning_records", latest["training_records"]))
        previous_pairs = int(latest_metrics.get("consecutive_examples", 0))
        current_pairs = int(build_learning_status(history)["consecutive_examples"])
        new_records = history.valid_mood_record_count - previous_records
        new_pairs = current_pairs - previous_pairs
        if new_records < 6 or new_pairs < 6:
            return {
                "status": "awaiting_new_records",
                "message": (
                    "Collect at least six additional valid records that create six new "
                    "consecutive next-day examples before repeating a rejected evaluation."
                ),
                "learning": build_learning_status(history),
                "active_model": None,
                "candidates": [],
            }

    incumbent = None
    validation_after = None
    if active is not None:
        active_metrics = _decode_metrics(active.get("evaluation_metrics"))
        validation_after = _training_through(active_metrics)
        if validation_after is None:
            raise ModelArtifactError("The active model is missing its training cutoff date.")
        incumbent = artifact_store.load(
            user_id,
            active.get("artifact_location"),
            active.get("artifact_signature"),
            secret_key,
        )

    report, examples = evaluate_personal_model(history, validation_after)
    if report["status"] != "evaluated":
        status = (
            "awaiting_new_records"
            if active is not None and report["status"] == "insufficient_consecutive_data"
            else report["status"]
        )
        return {
            "status": status,
            "message": (
                "Collect at least six new consecutive next-day examples after the active model's training period before retraining."
                if status == "awaiting_new_records"
                else report["message"]
            ),
            "learning": report["learning"],
            "active_model": _model_summary(active),
            "candidates": [],
        }

    eligible = [candidate for candidate in report["candidates"] if candidate["eligible"]]
    if incumbent is not None and validation_after is not None:
        for candidate in eligible:
            comparison = _compare_with_active(candidate, incumbent, examples, validation_after)
            candidate["incumbent_comparison"] = comparison
            if comparison is None:
                candidate.update(
                    eligible=False,
                    status="rejected",
                    reason="There are not enough later validation rows shared with the active model.",
                )
            elif not comparison["improved"]:
                candidate.update(
                    eligible=False,
                    status="rejected",
                    reason="The candidate did not outperform the active model on later records.",
                )
        eligible = [candidate for candidate in report["candidates"] if candidate["eligible"]]

    selected = min(
        eligible,
        key=lambda candidate: candidate["metrics"]["mae"],
        default=None,
    )
    active_summary = _persist_evaluations(
        database,
        user_id,
        history.valid_mood_record_count,
        report,
        examples,
        selected,
        artifact_store,
        secret_key,
        int(active["id"]) if active else None,
    )
    return {
        "status": "model_activated" if selected else (
            "active_model_retained" if active is not None else "no_reliable_model"
        ),
        "message": (
            "A personalized model passed chronological validation and was activated."
            if selected
            else "No candidate met the conservative activation criteria; no prediction model was activated."
        ),
        "learning": report["learning"],
        "baseline": report.get("baseline"),
        "validation_strategy": report.get("validation_strategy"),
        "training_target_through": report.get("training_target_through"),
        "candidates": [_candidate_output(candidate) for candidate in report["candidates"]],
        "active_model": active_summary or _model_summary(active),
    }
