import secrets

from flask import current_app, request, session


def get_csrf_token():
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def validate_csrf():
    if current_app.config.get("TESTING"):
        return True
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form
    supplied = request.headers.get("X-CSRF-Token") or payload.get("csrf_token")
    expected = session.get("csrf_token")
    return bool(supplied and expected and secrets.compare_digest(supplied, expected))
