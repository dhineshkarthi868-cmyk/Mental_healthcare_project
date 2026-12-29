import unittest

from app import create_app


class ConfigForTests:
    SECRET_KEY = "test-only-secret"
    ENV = "testing"
    MYSQL_HOST = "localhost"
    MYSQL_PORT = 3306
    MYSQL_DATABASE = "mindcare_ai"
    MYSQL_USER = "root"
    MYSQL_PASSWORD = ""
    HOST = "127.0.0.1"
    PORT = 5000
    DEBUG = False


class MindCareAppTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(ConfigForTests)
        self.app.config.update(TESTING=True)
        self.app.extensions["database"].health_check = lambda: True
        self.client = self.app.test_client()

    def test_landing_page(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"MindCare", response.data)

    def test_api_health(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["data"]["database"], "connected")

    def test_api_health_reports_database_unavailable(self):
        self.app.extensions["database"].health_check = lambda: False
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 503)
        payload = response.get_json()
        self.assertFalse(payload["success"])
        self.assertEqual(payload["data"]["database"], "unavailable")

    def test_not_found_json(self):
        response = self.client.get("/missing")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.get_json()["error"]["code"], "NOT_FOUND")

    def test_security_header(self):
        response = self.client.get("/health")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")


if __name__ == "__main__":
    unittest.main()
