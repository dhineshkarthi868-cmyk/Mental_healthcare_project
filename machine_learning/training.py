from datetime import date
from typing import Any

from machine_learning.evaluation import (
    MAX_ACCEPTED_MAE,
    MIN_BASELINE_IMPROVEMENT,
    MIN_RANDOM_FOREST_TRAINING_EXAMPLES,
    MIN_TOTAL_EXAMPLES,
    evaluate_models,
)
from machine_learning.feature_engineering import build_supervised_examples, summarize_history
from machine_learning.preprocessing import LEARNING_RECORDS_REQUIRED, PreprocessingResult


def build_learning_status(result: PreprocessingResult) -> dict[str, Any]:
    records = result.records
    examples = build_supervised_examples(records)
    valid_records = result.valid_mood_record_count
    remaining = max(0, LEARNING_RECORDS_REQUIRED - valid_records)
    if valid_records < LEARNING_RECORDS_REQUIRED:
        status = "learning"
        message = (
            f"Collect {remaining} more valid mood records before personalized model evaluation."
        )
    elif len(examples) < MIN_TOTAL_EXAMPLES:
        status = "insufficient_consecutive_data"
        message = (
            f"The learning period is complete, but at least {MIN_TOTAL_EXAMPLES} "
            "usable consecutive next-day examples are needed for evaluation."
        )
    else:
        status = "eligible_for_evaluation"
        message = (
            "The initial learning period is complete. A model must pass chronological "
            "validation before any personalized prediction is enabled."
        )

    progress = min(100, round(valid_records / LEARNING_RECORDS_REQUIRED * 100))
    return {
        "available": True,
        "status": status,
        "valid_records": valid_records,
        "raw_records": result.raw_records,
        "rejected_records": result.rejected_records,
        "rejection_reasons": result.rejection_reasons,
        "required_records": LEARNING_RECORDS_REQUIRED,
        "remaining_records": remaining,
        "progress_percent": progress,
        "consecutive_examples": int(len(examples)),
        "minimum_consecutive_examples": MIN_TOTAL_EXAMPLES,
        "eligible_for_evaluation": status == "eligible_for_evaluation",
        "message": message,
        "statistics": summarize_history(records),
        "history": [
            {
                "date": record["date"].isoformat(),
                "mood_rating": record["mood_rating"],
                "sleep_hours": record["sleep_hours"],
                "work_hours": record["work_hours"],
                "social_hours": record["social_hours"],
            }
            for record in records[-60:]
        ],
    }


def evaluate_personal_model(
    result: PreprocessingResult,
    validation_after: date | None = None,
) -> tuple[dict[str, Any], Any]:
    learning = build_learning_status(result)
    if learning["valid_records"] < LEARNING_RECORDS_REQUIRED:
        return {
            "status": "insufficient_learning_data",
            "message": learning["message"],
            "learning": learning,
            "candidates": [],
        }, None

    examples = build_supervised_examples(result.records)
    if len(examples) < MIN_TOTAL_EXAMPLES:
        return {
            "status": "insufficient_consecutive_data",
            "message": learning["message"],
            "learning": learning,
            "candidates": [],
        }, examples

    report = evaluate_models(examples, validation_after=validation_after)
    report["learning"] = learning
    report["consecutive_examples"] = int(len(examples))
    report["minimums"] = {
        "training_examples": MIN_TOTAL_EXAMPLES - 6,
        "validation_examples": 6,
        "random_forest_training_examples": MIN_RANDOM_FOREST_TRAINING_EXAMPLES,
        "maximum_mae": MAX_ACCEPTED_MAE,
        "minimum_baseline_improvement": MIN_BASELINE_IMPROVEMENT,
    }
    return report, examples
