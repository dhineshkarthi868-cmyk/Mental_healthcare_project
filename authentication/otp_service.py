import hashlib
import hmac
import secrets


def generate_otp():
    return f"{secrets.randbelow(1_000_000):06d}"


def generate_reset_token():
    return secrets.token_urlsafe(32)


def hash_secret(secret, signing_key):
    return hmac.new(signing_key.encode("utf-8"), secret.encode("utf-8"), hashlib.sha256).hexdigest()


def secrets_equal(left, right):
    return hmac.compare_digest(left, right)
