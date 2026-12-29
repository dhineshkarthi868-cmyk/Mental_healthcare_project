import os

from flask import Blueprint, current_app, jsonify, request, session
from mysql.connector import Error, errorcode

from authentication.csrf import validate_csrf
from authentication.decorators import api_login_required
from machine_learning.model_manager import (
    ModelArtifactError,
    ModelConflictError,
    get_latest_evaluation,
    get_model_status,
    train_for_user,
)
from machine_learning.prediction import get_prediction_history, predict_next_day


machine_learning_bp = Blueprint("machine_learning", __name__)


def _api_error(action: str, error: Error):
    current_app.logger.error(
        "Personalized learning %s failed (MySQL error %s).",
        action,
        error.errno,
    )
    unavailable = {
        errorcode.CR_CONN_HOST_ERROR,
        errorcode.CR_CONNECTION_ERROR,
        errorcode.CR_SERVER_GONE_ERROR,
        errorcode.CR_SERVER_LOST,
    }
    status = 503 if error.errno in unavailable else 500
    return jsonify(
        success=False,
        message="Personalized learning data is temporarily unavailable.",
        data=None,
    ), status


@machine_learning_bp.before_request
def enforce_csrf():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not validate_csrf():
        return jsonify(
            success=False,
            message="Invalid security token.",
            data=None,
        ), 403
    return None


@machine_learning_bp.get("/api/model/status")
@api_login_required
def model_status():
    try:
        return jsonify(success=True, data=get_model_status(
            current_app.extensions["database"],
            session["user_id"],
        ))
    except Error as exc:
        return _api_error("status lookup", exc)
    except ModelArtifactError as exc:
        current_app.logger.error("Personalized model status could not be read: %s", exc)
        return jsonify(
            success=False,
            message="Personalized model metadata could not be verified.",
            data=None,
        ), 500


@machine_learning_bp.post("/api/model/train")
@api_login_required
def train_model():
    payload = request.get_json(silent=True)
    if payload is not None and not isinstance(payload, dict):
        return jsonify(success=False, message="Submit an optional JSON object.", data=None), 400
    if isinstance(payload, dict) and "user_id" in payload:
        return jsonify(
            success=False,
            message="User identity is taken from the authenticated session.",
            data=None,
        ), 422
    if isinstance(payload, dict) and set(payload) - {"csrf_token"}:
        return jsonify(
            success=False,
            message="Training does not accept user-supplied model options.",
            data=None,
        ), 422

    artifact_directory = current_app.config.get(
        "MODEL_ARTIFACT_DIR",
        os.path.join(current_app.instance_path, "models"),
    )
    try:
        result = train_for_user(
            current_app.extensions["database"],
            session["user_id"],
            artifact_directory,
            current_app.secret_key,
        )
    except Error as exc:
        return _api_error("training", exc)
    except ModelArtifactError as exc:
        current_app.logger.error("Personalized model training stopped: %s", exc)
        return jsonify(
            success=False,
            message="The personalized model could not be safely loaded or stored.",
            data=None,
        ), 500
    except ModelConflictError as exc:
        return jsonify(
            success=False,
            message=str(exc),
            data=None,
        ), 409
    return jsonify(success=True, message=result["message"], data=result)


@machine_learning_bp.get("/api/prediction/next-day")
@api_login_required
def next_day_prediction():
    artifact_directory = current_app.config.get(
        "MODEL_ARTIFACT_DIR",
        os.path.join(current_app.instance_path, "models"),
    )
    try:
        result = predict_next_day(
            current_app.extensions["database"],
            session["user_id"],
            artifact_directory,
            current_app.secret_key,
        )
    except Error as exc:
        return _api_error("prediction", exc)
    except ModelArtifactError as exc:
        current_app.logger.error("Personalized prediction stopped: %s", exc)
        return jsonify(
            success=False,
            message="The personalized prediction model could not be verified.",
            data=None,
        ), 500
    return jsonify(success=True, data=result)
@machine_learning_bp.get("/api/prediction/history")
@api_login_required
def prediction_history():
    try:
        records = get_prediction_history(
            current_app.extensions["database"],
            session["user_id"],
        )
    except Error as exc:
        return _api_error("history lookup", exc)
    return jsonify(success=True, data={"records": records})


@machine_learning_bp.get("/api/model/evaluation")
@api_login_required
def model_evaluation():
    try:
        result = get_latest_evaluation(
            current_app.extensions["database"],
            session["user_id"],
        )
    except Error as exc:
        return _api_error("evaluation lookup", exc)
    except ModelArtifactError as exc:
        current_app.logger.error("Personalized model evaluation could not be read: %s", exc)
        return jsonify(
            success=False,
            message="Personalized model evaluation could not be verified.",
            data=None,
        ), 500
    return jsonify(success=True, data=result)
