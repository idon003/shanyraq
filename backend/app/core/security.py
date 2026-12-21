import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import settings
from app.models import User

hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def create_token(user: User, token_type: str) -> str:
    """token_type is "access" (short lived) or "refresh" (long lived)."""
    if token_type == "access":
        lifetime = timedelta(minutes=settings.access_token_expire_minutes)
    else:
        lifetime = timedelta(days=settings.refresh_token_expire_days)

    payload = {
        "sub": str(user.id),
        "tid": user.tenant_id,
        "ver": user.token_version,
        "type": token_type,
        "exp": datetime.now(timezone.utc) + lifetime,
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_token(token: str, token_type: str) -> dict:
    """Return the token payload. Raises jwt.PyJWTError if it is not valid."""
    payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    if payload.get("type") != token_type:
        raise jwt.InvalidTokenError("wrong token type")
    return payload


def hash_invite_token(token: str) -> str:
    # A plain SHA-256 is enough here: the token is long and random, so unlike a
    # password it cannot be guessed, and we need to look it up by its hash.
    return hashlib.sha256(token.encode()).hexdigest()


def new_invite_token() -> tuple[str, str]:
    """Return a new random invite token and the hash to store."""
    token = secrets.token_urlsafe(32)
    return token, hash_invite_token(token)
