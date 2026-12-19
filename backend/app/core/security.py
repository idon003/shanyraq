from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import settings

hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def create_token(user_id: int, tenant_id: int, token_type: str) -> str:
    """token_type is "access" (short lived) or "refresh" (long lived)."""
    if token_type == "access":
        lifetime = timedelta(minutes=settings.access_token_expire_minutes)
    else:
        lifetime = timedelta(days=settings.refresh_token_expire_days)

    payload = {
        "sub": str(user_id),
        "tid": tenant_id,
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
