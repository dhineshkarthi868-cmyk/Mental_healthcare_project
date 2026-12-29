from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping

from mysql.connector import Error


CHECKIN_FIELDS = ("mood_rating", "sleep_hours", "work_hours", "social_hours")
MOOD_MINIMUM = 1
MOOD_MAXIMUM = 5
HOURS_MINIMUM = 0
HOURS_MAXIMUM = 24
LEARNING_RECORDS_REQUIRED = 60


@dataclass(frozen=True)
class PreprocessingResult:
    records: list[dict[str, Any]]
    raw_records: int
    rejected_records: int
    rejection_reasons: dict[str, int]

    @property
    def valid_mood_records(self) -> list[dict[str, Any]]:
        return [record for record in self.records if record["mood_rating"] is not None]

    @property
    def valid_mood_record_count(self) -> int:
        return sum(record["mood_rating"] is not None for record in self.records)


def _parse_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _parse_number(value: Any, minimum: int, maximum: int, integer: bool = False) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError from None
    if not number.is_finite() or number < minimum or number > maximum:
        raise ValueError
    if integer and number != number.to_integral_value():
        raise ValueError
    return float(number)


def preprocess_records(rows: Iterable[Mapping[str, Any]]) -> PreprocessingResult:
    raw_records = list(rows)
    valid_records: list[dict[str, Any]] = []
    rejection_reasons: dict[str, int] = {}

    def reject(reason: str) -> None:
        rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1

    dated_records: list[dict[str, Any]] = []
    for row in raw_records:
        if not isinstance(row, Mapping):
            reject("invalid_record")
            continue
        record_date = _parse_date(row.get("checkin_date", row.get("date")))
        if record_date is None:
            reject("invalid_date")
            continue
        try:
            mood = _parse_number(row.get("mood_rating"), MOOD_MINIMUM, MOOD_MAXIMUM, integer=True)
        except ValueError:
            reject("invalid_mood_rating")
            continue
        if mood is None:
            reject("missing_mood_rating")

        record: dict[str, Any] = {
            "date": record_date,
            "mood_rating": int(mood) if mood is not None else None,
        }
        invalid_field = None
        for field in CHECKIN_FIELDS[1:]:
            try:
                record[field] = _parse_number(row.get(field), HOURS_MINIMUM, HOURS_MAXIMUM)
            except ValueError:
                invalid_field = field
                break
        if invalid_field is not None:
            reject(f"invalid_{invalid_field}")
            continue
        dated_records.append(record)

    date_counts: dict[date, int] = {}
    for record in dated_records:
        record_date = record["date"]
        date_counts[record_date] = date_counts.get(record_date, 0) + 1
    for record in dated_records:
        if date_counts[record["date"]] > 1:
            reject("duplicate_date")
        else:
            valid_records.append(record)

    valid_records.sort(key=lambda record: record["date"])
    mood_records = sum(record["mood_rating"] is not None for record in valid_records)
    rejected_records = len(raw_records) - mood_records
    return PreprocessingResult(
        records=valid_records,
        raw_records=len(raw_records),
        rejected_records=rejected_records,
        rejection_reasons=rejection_reasons,
    )


def fetch_user_history(database: Any, user_id: int) -> PreprocessingResult:
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise ValueError("A valid authenticated user ID is required.")

    connection = database.connect()
    try:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                SELECT checkin_date, mood_rating, sleep_hours, work_hours, social_hours
                FROM daily_checkins
                WHERE user_id = %s
                ORDER BY checkin_date ASC
                """,
                (user_id,),
            )
            rows = cursor.fetchall()
        return preprocess_records(rows)
    except Error:
        connection.rollback()
        raise
    finally:
        if connection.is_connected():
            connection.close()
