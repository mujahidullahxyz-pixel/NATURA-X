"""Registration, login and session management."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import get_current_user
from ..models import Project, Session, User
from ..schemas import LoginIn, RegisterIn, TokenOut, UserOut
from ..security import hash_password, new_token, session_expiry, token_hash, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _issue(db: DbSession, user: User) -> TokenOut:
    token = new_token()
    db.add(
        Session(user_id=user.id, token_hash=token_hash(token), expires_at=session_expiry())
    )
    db.commit()
    return TokenOut(token=token, user=UserOut(id=user.id, email=user.email, name=user.name))


@router.post("/register", response_model=TokenOut)
def register(payload: RegisterIn, db: DbSession = Depends(get_db)):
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
    return _issue(db, user)


@router.post("/login", response_model=TokenOut)
def login(payload: LoginIn, db: DbSession = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if not user or not verify_password(payload.password, user.password_hash, user.password_salt):
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    return _issue(db, user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut(id=user.id, email=user.email, name=user.name)


@router.post("/logout")
def logout(
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    for session in db.scalars(select(Session).where(Session.user_id == user.id)).all():
        db.delete(session)
    db.commit()
    return {"status": "signed_out"}
