import unittest

from app import create_app
from mysql.connector import Error, errorcode
from authentication.validation import validate_email, validate_password
from authentication.otp_service import generate_otp, generate_reset_token, hash_secret, secrets_equal
from authentication.password_service import hash_password, verify_password
from authentication.email_service import EmailDeliveryError, send_verification_email


class AuthConfig:
    SECRET_KEY = "test-auth-secret"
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
    OTP_EXPIRY_MINUTES = 5
    OTP_MAX_ATTEMPTS = 5
    OTP_RESEND_COOLDOWN = 60
    PASSWORD_RESET_EXPIRY_MINUTES = 15
    SMTP_SERVER = "smtp.gmail.com"
    SMTP_PORT = 587
    SMTP_EMAIL = ""
    SMTP_PASSWORD = ""


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(AuthConfig)
        self.client = self.app.test_client()

    def test_email_validation(self):
        self.assertTrue(validate_email("person@example.com"))
        self.assertFalse(validate_email("not-an-email"))

    def test_password_validation(self):
        self.assertTrue(validate_password("StrongPass1!"))
        self.assertFalse(validate_password("weak"))

    def test_password_hash_round_trip(self):
        password_hash = hash_password("StrongPass1!")
        self.assertNotIn("StrongPass1!", password_hash)
        self.assertTrue(verify_password("StrongPass1!", password_hash))
        self.assertFalse(verify_password("WrongPass1!", password_hash))

    def test_otp_is_six_digits_and_hashed_with_hmac(self):
        otp = generate_otp()
        self.assertRegex(otp, r"^\d{6}$")
        digest = hash_secret(otp, "test-auth-secret")
        self.assertTrue(secrets_equal(digest, hash_secret(otp, "test-auth-secret")))
        self.assertFalse(secrets_equal(digest, hash_secret("000000", "test-auth-secret")))

    def test_reset_token_is_secret(self):
        token = generate_reset_token()
        self.assertGreaterEqual(len(token), 32)

    def test_missing_smtp_configuration_is_reported_without_sending(self):
        with self.assertRaises(EmailDeliveryError):
            send_verification_email(
                {
                    "SMTP_EMAIL": "",
                    "SMTP_PASSWORD": "",
                    "SMTP_SERVER": "smtp.gmail.com",
                    "SMTP_PORT": 587,
                    "OTP_EXPIRY_MINUTES": 5,
                },
                "person@example.com",
                "Test User",
                "123456",
            )

    def test_registration_reports_database_unavailable(self):
        self.app.extensions["database"].connect = lambda: (_ for _ in ()).throw(
            Error(msg="connection unavailable", errno=errorcode.CR_CONN_HOST_ERROR)
        )
        response = self.client.post(
            "/api/auth/register",
            json={
                "full_name": "Test User",
                "email": "test@example.com",
                "password": "StrongPass1!",
                "confirm_password": "StrongPass1!",
            },
        )
        self.assertEqual(response.status_code, 503)
        self.assertIn("database cannot be reached", response.get_json()["message"])

    def test_registration_limit_is_three_attempts_per_minute(self):
        self.app.extensions["database"].connect = lambda: (_ for _ in ()).throw(
            Error(msg="connection unavailable", errno=errorcode.CR_CONN_HOST_ERROR)
        )
        payload = {
            "full_name": "Test User",
            "email": "test@example.com",
            "password": "StrongPass1!",
            "confirm_password": "StrongPass1!",
        }
        for _ in range(3):
            response = self.client.post("/api/auth/register", json=payload)
            self.assertEqual(response.status_code, 503)

        response = self.client.post("/api/auth/register", json=payload)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.get_json()["retry_after"], 60)

    def test_auth_pages_render(self):
        for path in (
            "/api/auth/register",
            "/api/auth/verify-email",
            "/api/auth/login",
            "/api/auth/forgot-password",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

    def test_verification_page_renders_pending_email(self):
        with self.client.session_transaction() as session:
            session["pending_verification_email"] = "person@example.com"
        response = self.client.get("/api/auth/verify-email")
        self.assertIn(b'value="person@example.com"', response.data)

    def test_verification_requires_email_even_with_six_digit_code(self):
        response = self.client.post(
            "/api/auth/verify-email",
            json={"otp": "123456"},
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.get_json()["message"], "Enter a valid email address.")

    def test_anonymous_status_and_dashboard_are_protected(self):
        status_response = self.client.get("/api/auth/status")
        self.assertEqual(status_response.status_code, 401)
        dashboard_response = self.client.get("/dashboard")
        self.assertEqual(dashboard_response.status_code, 302)

    def test_session_authentication_and_logout(self):
        with self.client.session_transaction() as session:
            session["user_id"] = 123
            session["full_name"] = "Test User"
        status_response = self.client.get("/api/auth/status")
        self.assertEqual(status_response.status_code, 200)
        dashboard_response = self.client.get("/dashboard")
        self.assertEqual(dashboard_response.status_code, 200)

        logout_response = self.client.post("/api/auth/logout", json={})
        self.assertEqual(logout_response.status_code, 200)
        status_response = self.client.get("/api/auth/status")
        self.assertEqual(status_response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
