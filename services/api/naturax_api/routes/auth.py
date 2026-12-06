"""Registration, login and session management."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..config import (
    COOKIE_DOMAIN,
    COOKIE_SAMESITE,
    COOKIE_SECURE,
    CSRF_COOKIE,
    DEFAULT_SESSION_DAYS,
    SESSION_COOKIE,
)
from ..db import get_db
from ..deps import get_current_user
from ..models import Project, Session, User
from ..ratelimit import client_key, login_limiter, register_limiter
from ..schemas import LoginIn, RegisterIn, TokenOut, UserOut
from ..security import (
    hash_password,
    new_csrf_token,
    new_token,
    session_expiry,
    token_hash,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

_COOKIE_MAX_AGE = DEFAULT_SESSION_DAYS * 24 * 3600


def _set_cookies(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=_COOKIE_MAX_AGE,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
        domain=COOKIE_DOMAIN,
    )
    # Readable by the app so it can echo it back in the CSRF header.
    response.set_cookie(
        CSRF_COOKIE,
        new_csrf_token(),
        max_age=_COOKIE_MAX_AGE,
        httponly=False,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
        domain=COOKIE_DOMAIN,
    )


def _clear_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", domain=COOKIE_DOMAIN)
    response.delete_cookie(CSRF_COOKIE, path="/", domain=COOKIE_DOMAIN)


def _too_many(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=429,
        detail="Too many attempts. Try again later.",
        headers={"Retry-After": str(retry_after)},
    )


def _issue(db: DbSession, user: User) -> tuple[str, TokenOut]:
    token = new_token()
    db.add(
        Session(user_id=user.id, token_hash=token_hash(token), expires_at=session_expiry())
    )
    db.commit()
    return token, TokenOut(
        token=token, user=UserOut(id=user.id, email=user.email, name=user.name)
    )


@router.post("/register", response_model=TokenOut)
def register(
    payload: RegisterIn,
    request: Request,
    response: Response,
    db: DbSession = Depends(get_db),
):
    rate_key = client_key(request, "register")
    retry = register_limiter.retry_after(rate_key)
    if retry:
        raise _too_many(retry)

    email = payload.email.strip().lower()
    if "@" not in email or len(email) < 5:
        raise HTTPException(status_code=400, detail="A valid email address is required.")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    password_hash, salt = hash_password(payload.password)
    user = User(
        email=email,
        name=payload.name.strip() or email.split("@")[0],
        password_hash=password_hash,
        password_salt=salt,
    )
    db.add(user)
    db.commit()
    db.add(Project(user_id=user.id, name="NX-001", description="Default research programme"))
    db.commit()
    register_limiter.record(rate_key)
    token, body = _issue(db, user)
    _set_cookies(response, token)
    return body


@router.post("/login", response_model=TokenOut)
def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    db: DbSession = Depends(get_db),
):
    email = payload.email.strip().lower()
    rate_key = client_key(request, f"login:{email}")
    retry = login_limiter.retry_after(rate_key)
    if retry:
        raise _too_many(retry)

    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(payload.password, user.password_hash, user.password_salt):
        login_limiter.record(rate_key)
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    login_limiter.reset(rate_key)
    token, body = _issue(db, user)
    _set_cookies(response, token)
    return body


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut(id=user.id, email=user.email, name=user.name)


@router.post("/logout")
def logout(
    response: Response,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    for session in db.scalars(select(Session).where(Session.user_id == user.id)).all():
        db.delete(session)
    db.commit()
    _clear_cookies(response)
    return {"status": "signed_out"}
