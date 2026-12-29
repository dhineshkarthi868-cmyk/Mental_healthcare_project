import unittest
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

from app import create_app


class DashboardConfig:
    SECRET_KEY = "test-dashboard-secret"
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


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(DashboardConfig)
        self.app.config.update(TESTING=True)
        self.client = self.app.test_client()
        self.database = self.app.extensions["database"]
        self.database.connect = MagicMock()
        with self.client.session_transaction() as session:
            session["user_id"] = 42
            session["full_name"] = "Test User"

    def fake_connection(self, records=None, fetchone=None):
        cursor = MagicMock()
        cursor.__enter__.return_value = cursor
        cursor.fetchall.return_value = records or []
        cursor.fetchone.return_value = fetchone
        connection = MagicMock()
        connection.cursor.return_value = cursor
        connection.is_connected.return_value = True
        self.database.connect = MagicMock(return_value=connection)
        return connection, cursor

    def test_dashboard_renders_unified_tracking_sections_and_navigation(self):
        response = self.client.get("/dashboard")
        self.assertEqual(response.status_code, 200)
        for section_id in (
            b'id="mood-daily-chart"',
            b'id="sleep-weekly-chart"',
            b'id="work-daily-chart"',
            b'id="recent-checkins"',
        ):
            with self.subTest(section=section_id):
                self.assertIn(section_id, response.data)
        for nav_item in (
            b"Overview",
            b"Daily Check-in",
            b"AI Prediction",
            b"Analytics",
            b"Reports",
            b"Settings",
            b"Logout",
        ):
            self.assertIn(nav_item, response.data)
        self.assertNotIn(b"Mood Tracker", response.data)
        self.assertNotIn(b"Sleep Monitor", response.data)
        self.assertNotIn(b"Activity Tracker", response.data)
        self.assertNotIn(b'id="checkin-dialog"', response.data)
        self.assertIn(b'href="/dashboard/daily-checkin"', response.data)

    def test_sidebar_items_open_separate_authenticated_pages(self):
        pages = {
            "daily-checkin": (b"<h1>Daily Check-in</h1>", b'id="checkin-form"'),
            "ai-prediction": (b"<h1>AI Prediction</h1>", b'id="learning-count"'),
            "analytics": (b"<h1>Analytics</h1>", b'id="week-mood"'),
            "reports": (b"<h1>Reports</h1>", b"Reports are not available yet"),
            "settings": (b"<h1>Settings</h1>", b"Profile editing and preferences are not available yet"),
        }
        for page, expected in pages.items():
            with self.subTest(page=page):
                response = self.client.get(f"/dashboard/{page}")
                self.assertEqual(response.status_code, 200)
                for text in expected:
                    self.assertIn(text, response.data)
                self.assertIn(f'href="/dashboard/{page}" aria-current="page"'.encode(), response.data)
                self.assertNotIn(b'id="mood-daily-chart"', response.data)

    def test_dashboard_subpages_require_authentication(self):
        with self.client.session_transaction() as session:
            session.clear()
        for page in ("daily-checkin", "ai-prediction", "analytics", "reports", "settings"):
            with self.subTest(page=page):
                response = self.client.get(f"/dashboard/{page}")
                self.assertEqual(response.status_code, 302)

    def test_unknown_dashboard_page_returns_not_found(self):
        response = self.client.get("/dashboard/not-a-page")
        self.assertEqual(response.status_code, 404)

    def test_dashboard_apis_require_authenticated_user(self):
        with self.client.session_transaction() as session:
            session.clear()
        for method, path in (
            ("get", "/api/dashboard/overview"),
            ("get", "/api/checkin/today"),
            ("get", "/api/checkin/history"),
            ("get", "/api/learning/status"),
            ("post", "/api/checkin"),
        ):
            with self.subTest(path=path):
                response = getattr(self.client, method)(path, json={})
                self.assertEqual(response.status_code, 401)

    def test_overview_uses_authenticated_user_and_actual_records(self):
        today = date.today()
        records = [
            {
                "checkin_date": today,
                "mood_rating": 4,
                "sleep_hours": Decimal("7.50"),
                "work_hours": Decimal("6.00"),
                "social_hours": Decimal("1.25"),
            },
            {
                "checkin_date": today - timedelta(days=1),
                "mood_rating": 3,
                "sleep_hours": Decimal("8.00"),
                "work_hours": None,
                "social_hours": Decimal("0.50"),
            },
        ]
        _, cursor = self.fake_connection(records=records, fetchone=None)
        response = self.client.get("/api/dashboard/overview")

        self.assertEqual(response.status_code, 200)
        data = response.get_json()["data"]
        self.assertEqual(data["today"]["mood_rating"], 4)
        self.assertEqual(data["today"]["sleep_hours"], 7.5)
        self.assertEqual(len(data["recent_checkins"]), 2)
        self.assertEqual(cursor.execute.call_args_list[0].args[1][0], 42)
        self.assertEqual(cursor.execute.call_args_list[1].args[1][0], 42)

    def test_new_user_overview_returns_empty_history(self):
        self.fake_connection(records=[], fetchone=None)
        response = self.client.get("/api/dashboard/overview")

        self.assertEqual(response.status_code, 200)
        data = response.get_json()["data"]
        self.assertIsNone(data["today"])
        self.assertIsNone(data["previous_mood"])
        self.assertEqual(data["records"], [])
        self.assertEqual(data["recent_checkins"], [])

    def test_post_checkin_saves_all_metrics_for_session_user(self):
        _, cursor = self.fake_connection()
        response = self.client.post(
            "/api/checkin",
            json={
                "user_id": 999,
                "mood_rating": 5,
                "sleep_hours": "7.25",
                "work_hours": "",
                "social_hours": "1.5",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(cursor.execute.call_args.args[1][0], 42)
        self.assertEqual(cursor.execute.call_args.args[1][2:], (5, Decimal("7.25"), None, Decimal("1.5")))
        self.assertEqual(response.get_json()["data"]["sleep_hours"], 7.25)

    def test_checkin_rejects_invalid_values_before_database_access(self):
        response = self.client.post(
            "/api/checkin",
            json={"mood_rating": 6, "sleep_hours": "7.25"},
        )

        self.assertEqual(response.status_code, 422)
        self.database.connect.assert_not_called()

    def test_checkin_requires_at_least_one_measurement(self):
        response = self.client.post(
            "/api/checkin",
            json={"mood_rating": None, "sleep_hours": "", "work_hours": None, "social_hours": ""},
        )

        self.assertEqual(response.status_code, 422)
        self.database.connect.assert_not_called()

    def test_put_updates_only_authenticated_users_today_record(self):
        _, cursor = self.fake_connection(fetchone={"id": 5})
        response = self.client.put(
            "/api/checkin/today",
            json={
                "mood_rating": 2,
                "sleep_hours": None,
                "work_hours": "8",
                "social_hours": None,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(cursor.execute.call_args_list[0].args[1], (42, date.today()))
        self.assertEqual(cursor.execute.call_args_list[1].args[1][-2:], (42, date.today()))

    def test_put_returns_not_found_when_today_has_no_record(self):
        _, cursor = self.fake_connection(fetchone=None)
        response = self.client.put(
            "/api/checkin/today",
            json={"mood_rating": 3, "sleep_hours": None, "work_hours": None, "social_hours": None},
        )

        self.assertEqual(response.status_code, 404)
        cursor.execute.assert_called_once()

    def test_today_and_history_return_user_scoped_records(self):
        today = date.today()
        _, cursor = self.fake_connection(
            records=[
                {
                    "checkin_date": today - timedelta(days=2),
                    "mood_rating": 2,
                    "sleep_hours": Decimal("6.50"),
                    "work_hours": None,
                    "social_hours": None,
                }
            ],
            fetchone={
                "checkin_date": today,
                "mood_rating": 4,
                "sleep_hours": Decimal("8.00"),
                "work_hours": Decimal("5.00"),
                "social_hours": Decimal("2.00"),
            },
        )
        today_response = self.client.get("/api/checkin/today")
        history_response = self.client.get("/api/checkin/history")

        self.assertEqual(today_response.get_json()["data"]["mood_rating"], 4)
        self.assertEqual(history_response.get_json()["data"]["records"][0]["mood_rating"], 2)
        for call in cursor.execute.call_args_list:
            self.assertEqual(call.args[1][0], 42)


if __name__ == "__main__":
    unittest.main()
