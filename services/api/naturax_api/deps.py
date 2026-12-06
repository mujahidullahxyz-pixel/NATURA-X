"""Shared API dependencies: cookie or bearer authentication plus CSRF."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .config import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE
from .db import get_db
from .models import Session, User
from .security import csrf_matches, token_hash

SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


def _bearer(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    return token or None


def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    db: DbSession = Depends(get_db),
) -> User:
    # Browsers authenticate with the HttpOnly session cookie; API clients may
    # still use a bearer token. Cookie-authenticated mutations require a
    # double-submit CSRF header, because cookies are sent automatically.
    token = _bearer(authorization)
    source = "bearer"
    if token is None:
        token = request.cookies.get(SESSION_COOKIE)
        source = "cookie"
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing session credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    session = db.scalar(select(Session).where(Session.token_hash == token_hash(token)))
    if session is None:
        raise HTTPException(status_code=401, detail="Invalid session.")
    expires = session.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        db.delete(session)
        db.commit()
        raise HTTPException(status_code=401, detail="Session expired.")
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Account not found.")

    if source == "cookie" and request.method.upper() not in SAFE_METHODS:
        if not csrf_matches(
            request.headers.get(CSRF_HEADER), request.cookies.get(CSRF_COOKIE)
        ):
            raise HTTPException(
                status_code=403,
                detail="Missing or invalid CSRF token for cookie-authenticated request.",
            )
    return user
