"""Password hashes in the format of Django, which the client expects."""

import base64
import hashlib
import secrets
import string

ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 1_000_000


def hash_password(password, salt=None, iterations=ITERATIONS):
    salt = salt or "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(22))
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations)
    return f"{ALGORITHM}${iterations}${salt}${base64.b64encode(digest).decode()}"


def unusable_password():
    """A value which no password matches."""
    return "!" + secrets.token_urlsafe(30)
