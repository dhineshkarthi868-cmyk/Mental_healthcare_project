import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock

from app import create_app
from machine_learning.evaluation import evaluate_models
from machine_learning.feature_engineering import FEATURE_COLUMNS, build_supervised_examples
from machine_learning.model_manager import ArtifactStore, ModelArtifactError, train_for_user
from machine_learning.preprocessing import preprocess_records
from machine_learning.prediction import predict_next_day
from machine_learning.training import build_learning_status


class MachineLearningConfig:
    SECRET_KEY = "test-machine-learning-secret"
    ENV = "testing"
    TESTING = True
    MYSQL_HOST = "localhost"
    MYSQL_PORT = 3306
    MYSQL_DATABASE = "mindcare_ai"
    MYSQL_USER = "root"
    MYSQL_PASSWORD = ""
    HOST = "127.0.0.1"
    PORT = 5000
    DEBUG = False


def make_records(count, start=date(2026, 1, 1), mood_values=None, optional_values=True):
    records = []
    for index in range(count):
        record_date = start + timedelta(days=index)
        mood = mood_values(index) if mood_values else 3 + index % 2
        records.append(
            {
                "checkin_date": record_date,
                "mood_rating": mood,
                "sleep_hours": 7.5 if optional_values else None,
                "work_hours": 6.0 if optional_values else None,
                "social_hours": 1.0 if optional_values else None,
            }
        )
    return records


class MemoryCursor:
    def __init__(self, database):
        self.database = database
        self.rows = []
        self.row = None
        self.lastrowid = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=None):
        params = params or ()
        statement = " ".join(query.lower().split())
        self.rows = []
        self.row = None
        if "from daily_checkins" in statement:
            self.database.last_history_user_id = params[0]
            self.rows = list(self.database.checkins)
        elif "from users" in statement:
            self.row = {"id": params[0]}
        elif "from personal_models" in statement and "is_active = true" in statement:
            self.row = next(
                (
                    model.copy()
                    for model in reversed(self.database.models)
                    if model["user_id"] == params[0]
                    and model["is_active"]
                    and model["model_status"] == "active"
                ),
                None,
            )
        elif "from personal_models" in statement:
            self.database.last_model_query_user_id = params[0]
            self.row = next(
                (
                    model.copy()
                    for model in reversed(self.database.models)
                    if model["user_id"] == params[0]
                ),
                None,
            )
        elif statement.startswith("insert into personal_models"):
            self.lastrowid = self.database.next_model_id
            self.database.next_model_id += 1
            self.database.models.append(
                {
                    "id": self.lastrowid,
                    "user_id": params[0],
                    "model_name": params[1],
                    "model_version": params[2],
                    "training_records": params[3],
                    "evaluation_metrics": params[4],
                    "artifact_location": None,
                    "artifact_signature": None,
                    "model_status": params[5],
                    "is_active": False,
                    "trained_at": None,
                }
            )
        elif statement.startswith("insert into mood_predictions"):
            self.database.predictions.append(
                {
                    "user_id": params[0],
                    "target_date": params[1],
                    "predicted_mood": params[2],
                    "model_id": params[3],
                }
            )
        elif statement.startswith("update personal_models set is_active = false"):
            for model in self.database.models:
                if model["user_id"] == params[0] and model["is_active"]:
                    model["is_active"] = False
                    model["model_status"] = "superseded"
        elif statement.startswith("update personal_models set model_version"):
            version, model_id, user_id = params
            self._update(model_id, user_id, model_version=version)
        elif statement.startswith("update personal_models set artifact_location"):
            location, signature, model_id, user_id = params
            self._update(
                model_id,
                user_id,
                artifact_location=location,
                artifact_signature=signature,
                model_status="active",
                is_active=True,
            )
        elif "from mood_predictions as p" in statement:
            self.database.last_prediction_user_id = params[0]
            self.rows = []
        elif "from mood_predictions" in statement:
            self.row = next(
                (
                    prediction.copy()
                    for prediction in self.database.predictions
                    if prediction["user_id"] == params[0]
                    and prediction["target_date"] == params[1]
                ),
                None,
            )
        else:
            raise AssertionError(f"Unexpected SQL in test double: {statement}")

    def _update(self, model_id, user_id, **changes):
        for model in self.database.models:
            if model["id"] == model_id and model["user_id"] == user_id:
                model.update(changes)
                return

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.row


class MemoryConnection:
    def __init__(self, database):
        self.database = database
        self.connected = True

    def cursor(self, **_kwargs):
        return MemoryCursor(self.database)

    def commit(self):
        return None

    def rollback(self):
        return None

    def is_connected(self):
        return self.connected

    def close(self):
        self.connected = False


class MemoryDatabase:
    def __init__(self, checkins):
        self.checkins = list(checkins)
        self.models = []
        self.predictions = []
        self.next_model_id = 1
        self.last_history_user_id = None
        self.last_model_query_user_id = None
        self.last_prediction_user_id = None

    def connect(self):
        return MemoryConnection(self)


class PreprocessingTests(unittest.TestCase):
    def test_empty_and_under_threshold_learning_progress(self):
        empty = preprocess_records([])
        self.assertEqual(build_learning_status(empty)["valid_records"], 0)
        self.assertEqual(build_learning_status(empty)["progress_percent"], 0)

        under = preprocess_records(make_records(59))
        status = build_learning_status(under)
        self.assertEqual(status["valid_records"], 59)
        self.assertEqual(status["remaining_records"], 1)
        self.assertEqual(status["status"], "learning")

    def test_exactly_sixty_valid_records_and_optional_missing_values(self):
        result = preprocess_records(make_records(60, optional_values=False))
        status = build_learning_status(result)
        self.assertEqual(status["valid_records"], 60)
        self.assertEqual(status["progress_percent"], 100)
        self.assertEqual(status["consecutive_examples"], 59)
        self.assertTrue(status["eligible_for_evaluation"])
        self.assertIsNone(result.records[0]["sleep_hours"])

    def test_invalid_mood_and_invalid_optional_values_are_rejected(self):
        rows = make_records(2)
        rows[0]["mood_rating"] = 6
        rows[1]["work_hours"] = float("nan")
        result = preprocess_records(rows)
        self.assertEqual(len(result.records), 0)
        self.assertEqual(result.rejected_records, 2)
        self.assertEqual(result.rejection_reasons["invalid_mood_rating"], 1)
        self.assertEqual(result.rejection_reasons["invalid_work_hours"], 1)

    def test_missing_mood_does_not_count_as_a_valid_learning_record(self):
        rows = make_records(1)
        rows[0]["mood_rating"] = None
        result = preprocess_records(rows)
        self.assertEqual(result.valid_mood_record_count, 0)
        self.assertEqual(len(result.records), 1)
        self.assertEqual(result.rejection_reasons["missing_mood_rating"], 1)

    def test_activity_only_records_remain_available_for_trend_statistics(self):
        rows = make_records(3)
        rows[0]["mood_rating"] = None
        rows[0]["sleep_hours"] = 9
        rows[1]["sleep_hours"] = 5

        result = preprocess_records(rows)
        status = build_learning_status(result)

        self.assertEqual(status["valid_records"], 2)
        self.assertEqual(status["statistics"]["sleep"]["count"], 3)
        self.assertEqual(status["statistics"]["mood"]["count"], 2)
        self.assertEqual(status["consecutive_examples"], 1)

    def test_duplicate_dates_are_rejected_and_records_are_sorted(self):
        rows = make_records(3)
        rows[2]["checkin_date"] = rows[1]["checkin_date"]
        result = preprocess_records([rows[2], rows[0], rows[1]])
        self.assertEqual([record["date"] for record in result.records], [rows[0]["checkin_date"]])
        self.assertEqual(result.rejection_reasons["duplicate_date"], 2)

    def test_sixty_nonconsecutive_records_do_not_enable_evaluation(self):
        records = make_records(60)
        for index, record in enumerate(records):
            record["checkin_date"] += timedelta(days=index)
        status = build_learning_status(preprocess_records(records))
        self.assertEqual(status["valid_records"], 60)
        self.assertEqual(status["consecutive_examples"], 0)
        self.assertEqual(status["status"], "insufficient_consecutive_data")


class FeatureAndEvaluationTests(unittest.TestCase):
    def test_features_use_only_history_before_the_target_date(self):
        records = preprocess_records(make_records(12)).records
        examples = build_supervised_examples(records)
        target_date = records[7]["date"]
        before = examples.loc[examples["target_date"] == target_date, list(FEATURE_COLUMNS)].iloc[0]
        records[7]["mood_rating"] = 1 if records[7]["mood_rating"] != 1 else 5
        changed = build_supervised_examples(records)
        after = changed.loc[changed["target_date"] == target_date, list(FEATURE_COLUMNS)].iloc[0]
        self.assertTrue(before.equals(after))
        self.assertNotEqual(
            examples.loc[examples["target_date"] == target_date, "target"].iloc[0],
            changed.loc[changed["target_date"] == target_date, "target"].iloc[0],
        )

    def test_only_adjacent_calendar_days_create_training_examples(self):
        records = make_records(5)
        records[2]["checkin_date"] += timedelta(days=1)
        normalized = preprocess_records(records).records
        examples = build_supervised_examples(normalized)
        self.assertTrue(all(
            (target - previous).days == 1
            for previous, target in zip(
                examples["target_date"].iloc[:-1],
                examples["target_date"].iloc[1:],
            )
        ))
        self.assertLess(len(examples), len(records) - 1)

    def test_baseline_linear_ridge_and_random_forest_gate_are_evaluated_chronologically(self):
        records = preprocess_records(make_records(60, mood_values=lambda index: 3 + index % 2)).records
        examples = build_supervised_examples(records)
        report = evaluate_models(examples)
        self.assertEqual(report["validation_strategy"], "chronological_holdout")
        self.assertLess(
            date.fromisoformat(report["training_target_through"]),
            date.fromisoformat(report["validation_target_from"]),
        )
        self.assertIsNotNone(report["baseline"]["mae"])
        candidate_map = {candidate["model_name"]: candidate for candidate in report["candidates"]}
        self.assertIn("mae", candidate_map["linear_regression"]["metrics"])
        self.assertIn("rmse", candidate_map["ridge_regression"]["metrics"])
        self.assertTrue(candidate_map["linear_regression"]["eligible"])
        self.assertEqual(
            candidate_map["random_forest_regression"]["status"],
            "deferred_insufficient_data",
        )

    def test_models_are_rejected_when_the_baseline_cannot_be_beaten(self):
        records = preprocess_records(make_records(60, mood_values=lambda _index: 3)).records
        report = evaluate_models(build_supervised_examples(records))
        candidates = [
            candidate
            for candidate in report["candidates"]
            if candidate["model_name"] != "random_forest_regression"
        ]
        self.assertTrue(all(not candidate["eligible"] for candidate in candidates))
        self.assertTrue(all(candidate["metrics"]["baseline_improvement"] is None for candidate in candidates))

    def test_missing_optional_features_remain_missing_without_imputation(self):
        records = preprocess_records(make_records(60, optional_values=False)).records
        examples = build_supervised_examples(records)
        self.assertTrue(examples["previous_sleep_hours"].isna().all())
        report = evaluate_models(examples)
        linear = next(item for item in report["candidates"] if item["model_name"] == "linear_regression")
        self.assertNotIn("previous_sleep_hours", linear["feature_columns"])


class ArtifactStoreTests(unittest.TestCase):
    def test_artifacts_are_user_scoped_signed_and_outside_public_static(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = ArtifactStore(temporary_directory)
            from sklearn.linear_model import LinearRegression

            model = LinearRegression().fit([[1], [2]], [2, 3])
            location, signature = store.save(
                42,
                7,
                {
                    "model": model,
                    "feature_columns": ["previous_mood"],
                    "model_name": "linear_regression",
                },
                "test-signing-key",
            )
            loaded = store.load(42, location, signature, "test-signing-key")
            self.assertEqual(loaded["model_name"], "linear_regression")
            self.assertTrue((Path(temporary_directory) / location).is_file())
            with self.assertRaises(ModelArtifactError):
                store.load(43, location, signature, "test-signing-key")
            with self.assertRaises(ModelArtifactError):
                store.load(42, location, "0" * 64, "test-signing-key")
            with self.assertRaises(ModelArtifactError):
                store.load(42, "../static/model.joblib", signature, "test-signing-key")


class ModelLifecycleTests(unittest.TestCase):
    def test_qualified_model_activation_and_retraining_version_history(self):
        checkins = make_records(60, mood_values=lambda index: 3 + index % 2)
        database = MemoryDatabase(checkins)
        with tempfile.TemporaryDirectory() as artifact_directory:
            first = train_for_user(
                database,
                42,
                artifact_directory,
                "test-signing-key",
            )
            self.assertEqual(first["status"], "model_activated")
            first_model_id = first["active_model"]["id"]
            active_rows = [model for model in database.models if model["is_active"]]
            self.assertEqual(len(active_rows), 1)
            self.assertTrue(active_rows[0]["artifact_location"].startswith("user_42/"))

            database.checkins.extend(
                make_records(
                    7,
                    start=checkins[-1]["checkin_date"] + timedelta(days=1),
                    mood_values=lambda index: 3 + (index + 60) % 2,
                )
            )
            second = train_for_user(
                database,
                42,
                artifact_directory,
                "test-signing-key",
            )
            self.assertEqual(second["status"], "active_model_retained")
            self.assertEqual(second["active_model"]["id"], first_model_id)
            self.assertEqual(
                len([model for model in database.models if model["is_active"]]),
                1,
            )
            self.assertGreater(len(database.models), len(active_rows))
            self.assertEqual(database.last_history_user_id, 42)

    def test_rejected_evaluation_waits_for_six_new_usable_records(self):
        initial_records = make_records(60, mood_values=lambda _index: 3)
        database = MemoryDatabase(initial_records)
        with tempfile.TemporaryDirectory() as artifact_directory:
            first = train_for_user(
                database,
                42,
                artifact_directory,
                "test-signing-key",
            )
            model_count = len(database.models)
            repeated = train_for_user(
                database,
                42,
                artifact_directory,
                "test-signing-key",
            )
            self.assertEqual(first["status"], "no_reliable_model")
            self.assertEqual(repeated["status"], "awaiting_new_records")
            self.assertEqual(len(database.models), model_count)

            database.checkins.extend(
                make_records(
                    6,
                    start=initial_records[-1]["checkin_date"] + timedelta(days=1),
                    mood_values=lambda _index: 3,
                )
            )
            retrained = train_for_user(
                database,
                42,
                artifact_directory,
                "test-signing-key",
            )
        self.assertEqual(retrained["status"], "no_reliable_model")
        self.assertGreater(len(database.models), model_count)

    def test_next_day_prediction_is_bounded_and_persisted_per_user(self):
        database = MemoryDatabase(
            make_records(
                60,
                start=date.today() - timedelta(days=59),
                mood_values=lambda index: 3 + index % 2,
            )
        )
        with tempfile.TemporaryDirectory() as artifact_directory:
            trained = train_for_user(
                database,
                42,
                artifact_directory,
                "test-signing-key",
            )
            self.assertEqual(trained["status"], "model_activated")

            prediction = predict_next_day(
                database,
                42,
                artifact_directory,
                "test-signing-key",
            )

        self.assertTrue(prediction["available"])
        self.assertEqual(prediction["target_date"], (date.today() + timedelta(days=1)).isoformat())
        self.assertGreaterEqual(prediction["predicted_mood"], 1)
        self.assertLessEqual(prediction["predicted_mood"], 5)
        self.assertEqual(database.predictions[0]["user_id"], 42)
        self.assertEqual(database.predictions[0]["target_date"], date.today() + timedelta(days=1))


class ModelApiTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(MachineLearningConfig)
        self.client = self.app.test_client()
        self.database = self.app.extensions["database"]
        self.database.connect = MagicMock()
        with self.client.session_transaction() as session:
            session["user_id"] = 42
            session["full_name"] = "Test User"

    def test_all_model_and_prediction_apis_require_authentication(self):
        with self.client.session_transaction() as session:
            session.clear()
        for method, path in (
            ("get", "/api/learning/status"),
            ("get", "/api/model/status"),
            ("post", "/api/model/train"),
            ("get", "/api/prediction/next-day"),
            ("get", "/api/prediction/history"),
            ("get", "/api/model/evaluation"),
        ):
            with self.subTest(path=path):
                response = getattr(self.client, method)(path, json={})
                self.assertEqual(response.status_code, 401)

    def test_training_rejects_user_supplied_identity(self):
        response = self.client.post("/api/model/train", json={"user_id": 999})
        self.assertEqual(response.status_code, 422)
        self.database.connect.assert_not_called()

    def test_training_with_empty_history_does_not_activate_a_model(self):
        database = MemoryDatabase([])
        self.app.extensions["database"].connect = database.connect
        with tempfile.TemporaryDirectory() as artifact_directory:
            self.app.config["MODEL_ARTIFACT_DIR"] = artifact_directory
            response = self.client.post("/api/model/train", json={})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["data"]["status"], "insufficient_learning_data")
        self.assertFalse(database.models)

    def test_user_id_is_taken_from_the_authenticated_session(self):
        database = MemoryDatabase([])
        self.app.extensions["database"].connect = database.connect
        response = self.client.get("/api/learning/status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(database.last_history_user_id, 42)

    def test_model_status_and_prediction_history_are_scoped_to_the_session(self):
        database = MemoryDatabase([])
        self.app.extensions["database"].connect = database.connect
        status = self.client.get("/api/model/status")
        evaluation = self.client.get("/api/model/evaluation")
        history = self.client.get("/api/prediction/history")
        self.assertEqual(status.status_code, 200)
        self.assertEqual(evaluation.status_code, 200)
        self.assertEqual(history.status_code, 200)
        self.assertEqual(database.last_model_query_user_id, 42)
        self.assertEqual(database.last_prediction_user_id, 42)

    def test_authenticated_training_and_prediction_apis(self):
        database = MemoryDatabase(
            make_records(
                60,
                start=date.today() - timedelta(days=59),
                mood_values=lambda index: 3 + index % 2,
            )
        )
        self.app.extensions["database"].connect = database.connect
        with tempfile.TemporaryDirectory() as artifact_directory:
            self.app.config["MODEL_ARTIFACT_DIR"] = artifact_directory
            trained = self.client.post("/api/model/train", json={})
            prediction = self.client.get("/api/prediction/next-day")
        self.assertEqual(trained.status_code, 200)
        self.assertEqual(trained.get_json()["data"]["status"], "model_activated")
        self.assertEqual(prediction.status_code, 200)
        self.assertTrue(prediction.get_json()["data"]["available"])
        self.client.get("/api/prediction/next-day")
        self.assertEqual(len(database.predictions), 1)


if __name__ == "__main__":
    unittest.main()
