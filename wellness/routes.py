from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, jsonify, request, session
from mysql.connector import Error, errorcode

from authentication.csrf import validate_csrf
from authentication.decorators import api_login_required


wellness_bp = Blueprint("wellness", __name__)
CHECKIN_FIELDS = ("mood_rating", "sleep_hours", "work_hours", "social_hours")


def _response(success, message, status=200, **extra):
    payload = {"success": success, "message": message, "data": None}
    payload.update(extra)
    return jsonify(payload), status


def _database_failure(action, error):
    current_app.logger.error(
        "Dashboard %s failed (MySQL error %s).",
        action,
        error.errno,
    )
    unavailable_errors = (
        errorcode.CR_CONN_HOST_ERROR,
        errorcode.CR_CONNECTION_ERROR,
        errorcode.CR_SERVER_GONE_ERROR,
        errorcode.CR_SERVER_LOST,
    )
    status = 503 if error.errno in unavailable_errors else 500
    return _response(False, "Dashboard data is temporarily unavailable.", status)


def _close_connection(connection):
    if connection is not None and connection.is_connected():
        connection.close()


def _parse_number(value, field, minimum, maximum, integer=False):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError(f"Enter a valid {field.replace('_', ' ')}.")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"Enter a valid {field.replace('_', ' ')}.") from None
    if not number.is_finite() or number < minimum or number > maximum:
        raise ValueError(
            f"{field.replace('_', ' ').capitalize()} must be between {minimum} and {maximum}."
        )
    if integer and number != number.to_integral_value():
        raise ValueError("Choose a whole-number mood rating from 1 to 5.")
    if not integer and max(-number.as_tuple().exponent, 0) > 2:
        raise ValueError(f"{field.replace('_', ' ').capitalize()} can have at most 2 decimal places.")
    return int(number) if integer else number


def _parse_checkin(data):
    return {
        "mood_rating": _parse_number(data.get("mood_rating"), "mood_rating", 1, 5, integer=True),
        "sleep_hours": _parse_number(data.get("sleep_hours"), "sleep_hours", 0, 24),
        "work_hours": _parse_number(data.get("work_hours"), "work_hours", 0, 24),
        "social_hours": _parse_number(data.get("social_hours"), "social_hours", 0, 24),
    }


def _serialize_record(row):
    record_date = row["checkin_date"]
    if hasattr(record_date, "isoformat"):
        record_date = record_date.isoformat()
    return {
        "date": record_date,
        "mood_rating": row["mood_rating"],
        "sleep_hours": float(row["sleep_hours"]) if row["sleep_hours"] is not None else None,
        "work_hours": float(row["work_hours"]) if row["work_hours"] is not None else None,
        "social_hours": float(row["social_hours"]) if row["social_hours"] is not None else None,
    }


def _history_query(cursor, user_id, first_day):
    cursor.execute(
        """
        SELECT checkin_date, mood_rating, sleep_hours, work_hours, social_hours
        FROM daily_checkins
        WHERE user_id = %s AND checkin_date >= %s
        ORDER BY checkin_date DESC
        LIMIT 365
        """,
        (user_id, first_day),
    )
    return [_serialize_record(row) for row in cursor.fetchall()]


def _load_history(user_id, action):
    connection = None
    try:
        connection = current_app.extensions["database"].connect()
        with connection.cursor(dictionary=True) as cursor:
            records = _history_query(cursor, user_id, date.today() - timedelta(days=364))
        return records
    except Error as exc:
        if connection:
            connection.rollback()
        return _database_failure(action, exc)
    finally:
        _close_connection(connection)


@wellness_bp.before_request
def enforce_csrf():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not validate_csrf():
        return _response(False, "Invalid security token.", 403)
    return None


@wellness_bp.get("/api/dashboard/overview")
@api_login_required
def dashboard_overview():
    user_id = session["user_id"]
    today = date.today()
    connection = None
    try:
        connection = current_app.extensions["database"].connect()
        with connection.cursor(dictionary=True) as cursor:
            records = _history_query(cursor, user_id, today - timedelta(days=364))
            cursor.execute(
                """
                SELECT checkin_date, mood_rating
                FROM daily_checkins
                WHERE user_id = %s AND mood_rating IS NOT NULL AND checkin_date < %s
                ORDER BY checkin_date DESC
                LIMIT 1
                """,
                (user_id, today),
            )
            previous_mood = cursor.fetchone()
    except Error as exc:
        if connection:
            connection.rollback()
        return _database_failure("overview", exc)
    finally:
        _close_connection(connection)

    records.reverse()
    today_text = today.isoformat()
    today_record = next((record for record in records if record["date"] == today_text), None)
    return jsonify(
        success=True,
        data={
            "user": {"full_name": session.get("full_name", "")},
            "today": today_record,
            "previous_mood": (
                {
                    "date": previous_mood["checkin_date"].isoformat(),
                    "mood_rating": previous_mood["mood_rating"],
                }
                if previous_mood
                else None
            ),
            "records": records,
            "recent_checkins": list(reversed(records[-7:])),
            "learning": {
                "available": False,
                "progress_percent": None,
                "completed_lessons": 0,
                "total_lessons": 0,
                "message": "Learning content is not available yet.",
            },
        },
    )


@wellness_bp.get("/api/checkin/today")
@api_login_required
def get_today_checkin():
    today = date.today()
    connection = None
    try:
        connection = current_app.extensions["database"].connect()
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                SELECT checkin_date, mood_rating, sleep_hours, work_hours, social_hours
                FROM daily_checkins
                WHERE user_id = %s AND checkin_date = %s
                """,
                (session["user_id"], today),
            )
            row = cursor.fetchone()
        return jsonify(success=True, data=_serialize_record(row) if row else None)
    except Error as exc:
        if connection:
            connection.rollback()
        return _database_failure("today's check-in lookup", exc)
    finally:
        _close_connection(connection)


@wellness_bp.get("/api/checkin/history")
@api_login_required
def get_checkin_history():
    result = _load_history(session["user_id"], "check-in history")
    if isinstance(result, tuple):
        return result
    return jsonify(success=True, data={"records": list(reversed(result))})


def _save_checkin(data, update_only=False):
    if not isinstance(data, dict):
        return _response(False, "Submit check-in values as a JSON object.", 400)
    try:
        values = _parse_checkin(data)
    except ValueError as exc:
        return _response(False, str(exc), 422)
    if all(value is None for value in values.values()):
        return _response(False, "Enter at least one check-in value.", 422)

    user_id = session["user_id"]
    today = date.today()
    connection = None
    try:
        connection = current_app.extensions["database"].connect()
        with connection.cursor(dictionary=True) as cursor:
            if update_only:
                cursor.execute(
                    "SELECT id FROM daily_checkins WHERE user_id = %s AND checkin_date = %s",
                    (user_id, today),
                )
                if not cursor.fetchone():
                    return _response(False, "There is no check-in to edit today.", 404)
                cursor.execute(
                    """
                    UPDATE daily_checkins
                    SET mood_rating = %s, sleep_hours = %s,
                        work_hours = %s, social_hours = %s
                    WHERE user_id = %s AND checkin_date = %s
                    """,
                    (
                        values["mood_rating"],
                        values["sleep_hours"],
                        values["work_hours"],
                        values["social_hours"],
                        user_id,
                        today,
                    ),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO daily_checkins
                        (user_id, checkin_date, mood_rating, sleep_hours, work_hours, social_hours)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        mood_rating = VALUES(mood_rating),
                        sleep_hours = VALUES(sleep_hours),
                        work_hours = VALUES(work_hours),
                        social_hours = VALUES(social_hours)
                    """,
                    (
                        user_id,
                        today,
                        values["mood_rating"],
                        values["sleep_hours"],
                        values["work_hours"],
                        values["social_hours"],
                    ),
                )
            connection.commit()
    except Error as exc:
        if connection:
            connection.rollback()
        return _database_failure("check-in save", exc)
    finally:
        _close_connection(connection)

    record = {"date": today.isoformat()}
    record.update(
        {
            field: float(value) if isinstance(value, Decimal) else value
            for field, value in values.items()
        }
    )
    return jsonify(success=True, message="Daily check-in saved.", data=record)


@wellness_bp.post("/api/checkin")
@api_login_required
def create_checkin():
    data = request.get_json(silent=True)
    if data is None:
        data = request.form.to_dict()
    return _save_checkin(data)


@wellness_bp.put("/api/checkin/today")
@api_login_required
def update_today_checkin():
    data = request.get_json(silent=True)
    if data is None:
        data = request.form.to_dict()
    return _save_checkin(data, update_only=True)


@wellness_bp.get("/api/learning/status")
@api_login_required
def learning_status():
    from machine_learning.model_manager import get_learning_status

    try:
        result = get_learning_status(
            current_app.extensions["database"],
            session["user_id"],
        )
    except Error as exc:
        return _database_failure("learning status", exc)
    return jsonify(success=True, data=result)
