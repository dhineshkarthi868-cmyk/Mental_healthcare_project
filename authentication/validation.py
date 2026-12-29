import re


EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")


def validate_email(email):
    return isinstance(email, str) and bool(EMAIL_PATTERN.fullmatch(email.strip()))


def validate_password(password):
    if not isinstance(password, str) or len(password) < 10:
        return False
    return (
        re.search(r"[a-z]", password)
        and re.search(r"[A-Z]", password)
        and re.search(r"\d", password)
        and re.search(r"[!@#$%^&*(),.?\":{}\[\]|<>_\-+=]", password)
    )
