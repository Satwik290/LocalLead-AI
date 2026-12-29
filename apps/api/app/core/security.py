import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from fastapi import HTTPException, Request
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import system_session
from app.models import WorkspaceMember

ACCESS_LIFETIME = timedelta(minutes=15)
REFRESH_LIFETIME = timedelta(days=14)

_hasher = PasswordHasher()  # Argon2id
# Verified when the email is unknown, so both failures take the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def password_matches(password: str, password_hash: str | None) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (Argon2Error, InvalidHashError):
        return False
    return password_hash is not None


def _secret() -> str:
    # Development may run without one; a random per-process key then signs tokens.
    return get_settings().secret_key or _FALLBACK_KEY


_FALLBACK_KEY = secrets.token_urlsafe(48)


def make_access_token(user_id: uuid.UUID, lifetime: timedelta = ACCESS_LIFETIME) -> str:
    now = datetime.now(UTC)
    return jwt.encode({"sub": str(user_id), "iat": now, "exp": now + lifetime}, _secret(), "HS256")


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class Context:
    user_id: uuid.UUID
    workspace_id: uuid.UUID
    role: str


def current_context(request: Request) -> Context:
    """Dependency for every protected route: who is asking, and for which workspace."""
    try:
        claims = jwt.decode(
            request.cookies.get("access", ""),
            _secret(),
            algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        user_id = uuid.UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(401, "Please log in") from None
    with system_session() as s:
        member = s.scalars(
            select(WorkspaceMember).where(WorkspaceMember.user_id == user_id)
        ).first()
    if member is None:
        raise HTTPException(401, "Please log in")
    return Context(user_id, member.workspace_id, member.role)
