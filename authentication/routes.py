import secrets
import time

from flask import Blueprint, current_app, jsonify, request, session, url_for, render_template
from mysql.connector import Error, errorcode

from authentication.csrf import get_csrf_token, validate_csrf
from authentication.email_service import (
    EmailDeliveryError,
    send_password_changed_email,
    send_password_reset_email,
    send_verification_email,
)
from authentication.otp_service import generate_otp, generate_reset_token, hash_secret, secrets_equal
from authentication.password_service import hash_password, verify_password
from authentication.validation import validate_email, validate_password


auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _json(success, message, status=200, **extra):
    payload = {"success": success, "message": message}
    payload.update(extra)
    return jsonify(payload), status


def _payload():
    return request.get_json(silent=True) or request.form.to_dict()


def _rate_limit(key, limit, window_seconds):
    store = current_app.extensions["rate_limits"]
    now = time.monotonic()
    bucket = store.setdefault(key, [])
    bucket[:] = [timestamp for timestamp in bucket if now - timestamp < window_seconds]
    if len(bucket) >= limit:
        return False
    bucket.append(now)
    return True


def _signing_key():
    return current_app.config["SECRET_KEY"]


@auth_bp.before_request
def enforce_state_csrf():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not validate_csrf():
        return _json(False, "Invalid security token.", 403)


@auth_bp.get("/csrf-token")
def csrf_token():
    return _json(True, "Security token issued.", csrf_token=get_csrf_token())


@auth_bp.post("/register")
def register():
    data = _payload()
    full_name = str(data.get("full_name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = data.get("password", "")
    confirm_password = data.get("confirm_password", "")

    if len(full_name) < 2 or len(full_name) > 120:
        return _json(False, "Enter a valid full name.", 422)
    if not validate_email(email):
        return _json(False, "Enter a valid email address.", 422)
    if not validate_password(password):
        return _json(False, "Password must be at least 10 characters and include uppercase, lowercase, a number, and a symbol.", 422)
    if password != confirm_password:
        return _json(False, "Passwords do not match.", 422)
    if not _rate_limit(f"register:{request.remote_addr}", 3, 60):
        return _json(
            False,
            "Too many registration attempts. Please try again in 1 minute.",
            429,
            retry_after=60,
        )

    connection = None
    try:
        connection = current_app.extensions["database"].connect()
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute("SELECT id, is_verified FROM users WHERE email = %s", (email,))
            existing_user = cursor.fetchone()
            if existing_user:
                if not existing_user["is_verified"]:
                    session["pending_verification_email"] = email
                return _json(False, "An account could not be created with those details.", 409)

            password_hash = hash_password(password)
            otp = generate_otp()
            otp_hash = hash_secret(otp, _signing_key())

            cursor.execute(
                """
                INSERT INTO users (full_name, email, password_hash, is_verified)
                VALUES (%s, %s, %s, FALSE)
                """,
                (full_name, email, password_hash),
            )
            user_id = cursor.lastrowid
            cursor.execute(
                """
                INSERT INTO email_verifications
                    (user_id, otp_hash, expires_at, attempts, last_sent_at, verified_at)
                VALUES
                    (%s, %s, DATE_ADD(UTC_TIMESTAMP(), INTERVAL %s MINUTE), 0, UTC_TIMESTAMP(), NULL)
                """,
                (user_id, otp_hash, current_app.config["OTP_EXPIRY_MINUTES"]),
            )

            send_verification_email(
                current_app.config,
                email,
                full_name,
                otp,
            )
            connection.commit()
    except EmailDeliveryError:
        if connection:
            connection.rollback()
        return _json(False, "The verification email could not be sent. Registration was not completed.", 503)
    except Error as exc:
        if connection:
            connection.rollback()
        if exc.errno in (errorcode.CR_CONN_HOST_ERROR, errorcode.CR_CONNECTION_ERROR):
            current_app.logger.warning("Registration could not connect to MySQL (error %s).", exc.errno)
            return _json(False, "Registration is temporarily unavailable because the database cannot be reached. Start MySQL and try again.", 503)
        current_app.logger.error("Registration database operation failed (error %s).", exc.errno)
        return _json(False, "Unable to complete registration.", 500)
    finally:
        if connection and connection.is_connected():
            connection.close()

    session["pending_verification_email"] = email
    return _json(True, "Registration successful. Check your email for the verification code.", 201)


@auth_bp.post("/verify-email")
def verify_email():
    data = _payload()
    email = str(data.get("email", session.get("pending_verification_email", ""))).strip().lower()
    otp = "".join(str(data.get("otp", "")).split())

    if not validate_email(email):
        return _json(False, "Enter a valid email address.", 422)
    if not otp.isdigit() or len(otp) != 6:
        return _json(False, "Enter the six-digit verification code.", 422)
    if not _rate_limit(f"verify:{email}:{request.remote_addr}", 10, 300):
        return _json(False, "Too many verification attempts. Please try again later.", 429)

    connection = None
    try:
        connection = current_app.extensions["database"].connect()
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                SELECT u.id, ev.otp_hash, ev.expires_at, ev.attempts, ev.verified_at
                FROM users u
                JOIN email_verifications ev ON ev.user_id = u.id
                WHERE u.email = %s
                """,
                (email,),
            )
            row = cursor.fetchone()
            if not row:
                return _json(False, "The verification code is invalid or has expired.", 400)
            if row["verified_at"] is not None:
                return _json(False, "This verification code has already been used.", 400)

            cursor.execute("SELECT UTC_TIMESTAMP() AS now")
            now = cursor.fetchone()["now"]
            if row["expires_at"] <= now:
                return _json(False, "The verification code has expired.", 400)
            if row["attempts"] >= current_app.config["OTP_MAX_ATTEMPTS"]:
                return _json(False, "Maximum incorrect attempts reached. Request a new code.", 429)

            supplied_hash = hash_secret(otp, _signing_key())
            if not secrets_equal(supplied_hash, row["otp_hash"]):
                cursor.execute(
                    "UPDATE email_verifications SET attempts = attempts + 1 WHERE user_id = %s",
                    (row["id"],),
                )
                connection.commit()
                remaining = current_app.config["OTP_MAX_ATTEMPTS"] - row["attempts"] - 1
                return _json(False, "The verification code is incorrect.", 400, attempts_remaining=max(remaining, 0))

            cursor.execute(
                "UPDATE email_verifications SET verified_at = UTC_TIMESTAMP() WHERE user_id = %s",
                (row["id"],),
            )
            cursor.execute(
                "UPDATE users SET is_verified = TRUE WHERE id = %s",
                (row["id"],),
            )
            connection.commit()
    except Error:
        if connection:
            connection.rollback()
        return _json(False, "Unable to verify the account.", 500)
    finally:
        if connection and connection.is_connected():
            connection.close()

    session.pop("pending_verification_email", None)
    return _json(True, "Email verified successfully. You can now log in.")


@auth_bp.post("/resend-otp")
def resend_otp():
    data = _payload()
    email = str(data.get("email", session.get("pending_verification_email", ""))).strip().lower()
    if not validate_email(email):
        return _json(False, "Enter a valid email address.", 422)
    if not _rate_limit(f"resend:{email}:{request.remote_addr}", 5, 900):
        return _json(False, "Too many resend requests. Please try again later.", 429)

    connection = None
    try:
        connection = current_app.extensions["database"].connect()
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                SELECT u.id, u.full_name, ev.last_sent_at, ev.verified_at
                FROM users u
                JOIN email_verifications ev ON ev.user_id = u.id
                WHERE u.email = %s
                """,
                (email,),
            )
            row = cursor.fetchone()
            if not row:
                return _json(False, "Unable to resend the verification code.", 400)
            if row["verified_at"] is not None:
                return _json(False, "This account is already verified.", 400)

            cursor.execute("SELECT UTC_TIMESTAMP() AS now")
            now = cursor.fetchone()["now"]
            if row["last_sent_at"] is not None:
                elapsed = (now - row["last_sent_at"]).total_seconds()
                if elapsed < current_app.config["OTP_RESEND_COOLDOWN"]:
                    remaining = int(current_app.config["OTP_RESEND_COOLDOWN"] - elapsed)
                    return _json(False, "Please wait before requesting another code.", 429, retry_after=remaining)

            otp = generate_otp()
            otp_hash = hash_secret(otp, _signing_key())
            send_verification_email(current_app.config, email, row["full_name"], otp)
            cursor.execute(
                """
                UPDATE email_verifications
                SET otp_hash = %s,
                    expires_at = DATE_ADD(UTC_TIMESTAMP(), INTERVAL %s MINUTE),
                    attempts = 0,
                    last_sent_at = UTC_TIMESTAMP(),
                    verified_at = NULL
                WHERE user_id = %s
                """,
                (otp_hash, current_app.config["OTP_EXPIRY_MINUTES"], row["id"]),
            )
            connection.commit()
    except EmailDeliveryError:
        if connection:
            connection.rollback()
        return _json(False, "The verification email could not be sent.", 503)
    except Error:
        if connection:
            connection.rollback()
        return _json(False, "Unable to resend the verification code.", 500)
    finally:
        if connection and connection.is_connected():
            connection.close()

    return _json(True, "A new verification code has been sent.")


@auth_bp.post("/login")
def login():
    data = _payload()
    email = str(data.get("email", "")).strip().lower()
    password = data.get("password", "")
    if not _rate_limit(f"login:{email}:{request.remote_addr}", 10, 300):
        return _json(False, "Invalid email or password.", 429)

    connection = None
    try:
        connection = current_app.extensions["database"].connect()
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                "SELECT id, full_name, password_hash, is_verified FROM users WHERE email = %s",
                (email,),
            )
            user = cursor.fetchone()
    except Error:
        return _json(False, "Unable to complete login.", 500)
    finally:
        if connection and connection.is_connected():
            connection.close()

    if not user or not verify_password(password, user["password_hash"]):
        return _json(False, "Invalid email or password.", 401)
    if not user["is_verified"]:
        session["pending_verification_email"] = email
        return _json(False, "Verify your email address before logging in.", 403)

    session.clear()
    session.permanent = bool(data.get("remember"))
    session["user_id"] = user["id"]
    session["full_name"] = user["full_name"]
    session["csrf_token"] = secrets.token_urlsafe(32)
    return _json(True, "Login successful.", user={"id": user["id"], "full_name": user["full_name"]})


@auth_bp.post("/logout")
def logout():
    session.clear()
    return _json(True, "Logout successful.")


@auth_bp.post("/forgot-password")
def forgot_password():
    data = _payload()
    email = str(data.get("email", "")).strip().lower()
    if not validate_email(email):
        return _json(True, "If an account exists for that email, a password reset link has been sent.")

    connection = None
    try:
        connection = current_app.extensions["database"].connect()
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute("SELECT id, full_name, is_verified FROM users WHERE email = %s", (email,))
            user = cursor.fetchone()
            if user and user["is_verified"]:
                cursor.execute(
                    "UPDATE password_reset_tokens SET used_at = UTC_TIMESTAMP() WHERE user_id = %s AND used_at IS NULL",
                    (user["id"],),
                )
                token = generate_reset_token()
                token_hash = hash_secret(token, _signing_key())
                cursor.execute(
                    """
                    INSERT INTO password_reset_tokens
                        (user_id, token_hash, expires_at, used_at)
                    VALUES
                        (%s, %s, DATE_ADD(UTC_TIMESTAMP(), INTERVAL %s MINUTE), NULL)
                    """,
                    (user["id"], token_hash, current_app.config["PASSWORD_RESET_EXPIRY_MINUTES"]),
                )
                reset_url = url_for("reset_password_page", token=token, _external=True)
                send_password_reset_email(current_app.config, email, user["full_name"], reset_url)
                connection.commit()
    except EmailDeliveryError:
        if connection:
            connection.rollback()
    except Error:
        if connection:
            connection.rollback()
    finally:
        if connection and connection.is_connected():
            connection.close()

    return _json(True, "If an account exists for that email, a password reset link has been sent.")


@auth_bp.post("/reset-password")
def reset_password():
    data = _payload()
    token = str(data.get("token", "")).strip()
    password = data.get("password", "")
    confirm_password = data.get("confirm_password", "")
    if not token:
        return _json(False, "Invalid or expired reset link.", 400)
    if not validate_password(password):
        return _json(False, "Password must be at least 10 characters and include uppercase, lowercase, a number, and a symbol.", 422)
    if password != confirm_password:
        return _json(False, "Passwords do not match.", 422)

    token_hash = hash_secret(token, _signing_key())
    connection = None
    notification = None
    try:
        connection = current_app.extensions["database"].connect()
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                SELECT rt.id, rt.user_id, rt.expires_at, rt.used_at,
                       u.email, u.full_name
                FROM password_reset_tokens rt
                JOIN users u ON u.id = rt.user_id
                WHERE rt.token_hash = %s
                """,
                (token_hash,),
            )
            row = cursor.fetchone()
            if not row:
                return _json(False, "Invalid or expired reset link.", 400)
            if row["used_at"] is not None:
                return _json(False, "This reset link has already been used.", 400)
            cursor.execute("SELECT UTC_TIMESTAMP() AS now")
            if row["expires_at"] <= cursor.fetchone()["now"]:
                return _json(False, "Invalid or expired reset link.", 400)

            cursor.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s",
                (hash_password(password), row["user_id"]),
            )
            cursor.execute(
                "UPDATE password_reset_tokens SET used_at = UTC_TIMESTAMP() WHERE id = %s",
                (row["id"],),
            )
            connection.commit()
            notification = (row["email"], row["full_name"])
    except Error:
        if connection:
            connection.rollback()
        return _json(False, "Unable to reset the password.", 500)
    finally:
        if connection and connection.is_connected():
            connection.close()

    if notification:
        try:
            send_password_changed_email(current_app.config, notification[0], notification[1])
        except EmailDeliveryError:
            pass

    return _json(True, "Password reset successfully.")


@auth_bp.get("/status")
def status():
    user_id = session.get("user_id")
    if not user_id:
        return _json(False, "Anonymous session.", 401, authenticated=False)
    return _json(True, "Authenticated.", authenticated=True, user={"id": user_id, "full_name": session.get("full_name")})


@auth_bp.get("/register")
def register_page():
    return render_template("register.html", csrf_token=get_csrf_token())


@auth_bp.get("/verify-email")
def verify_page():
    return render_template(
        "verify_email.html",
        csrf_token=get_csrf_token(),
        pending_email=session.get("pending_verification_email", ""),
    )


@auth_bp.get("/login")
def login_page():
    return render_template("login.html", csrf_token=get_csrf_token())


@auth_bp.get("/forgot-password")
def forgot_password_page():
    return render_template("forgot_password.html", csrf_token=get_csrf_token())
