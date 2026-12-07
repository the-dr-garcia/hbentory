"""Request dependencies: DB session, Product API client, current user, role guards, CSRF.

Authorization lives here, so every route states its role in its signature:
`require_admin` for user management, `require_common` for stock. A stock route
never reads a branch from the request; it uses the session user's branch.
"""
from __future__ import annotations

import hashlib
import secrets
from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import User, UserRole
from app.services.product_client import ProductClient

SESSION_USER_KEY = "uid"
SESSION_FINGERPRINT_KEY = "pwd"
CSRF_KEY = "csrf"


class LoginRequired(Exception):
    """The route needs a logged-in user; main.py turns this into a redirect to /login."""


def get_db() -> Iterator[Session]:
    # Routes commit explicitly (services only flush); anything uncommitted is
    # rolled back when the session closes.
    with SessionLocal() as session:
        yield session


def get_products() -> ProductClient:
    return ProductClient()


# ---------- session ----------
def password_fingerprint(user: User) -> str:
    """Changes whenever the password changes, so sessions opened before stop working."""
    return hashlib.sha256(user.password_hash.encode()).hexdigest()[:16]


def start_session(request: Request, user: User) -> None:
    request.session.clear()  # also rotates the CSRF token
    request.session[SESSION_USER_KEY] = user.id
    request.session[SESSION_FINGERPRINT_KEY] = password_fingerprint(user)
    request.session[CSRF_KEY] = secrets.token_urlsafe(32)


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    user_id = request.session.get(SESSION_USER_KEY)
    if user_id is None:
        return None
    user = db.get(User, user_id)
    # The cookie is only signed, not stored, so it's re-checked on every request:
    # a soft-deleted user, or one whose password changed, is logged out at once.
    if (
        user is None
        or not user.is_active
        or request.session.get(SESSION_FINGERPRINT_KEY) != password_fingerprint(user)
    ):
        request.session.clear()
        return None
    return user


# ---------- role guards ----------
def require_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise LoginRequired()
    return user


def require_admin(user: User = Depends(require_user)) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the administrator can manage users.")
    return user


def require_common(user: User = Depends(require_user)) -> User:
    if user.role != UserRole.COMMON or user.branch_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only branch users can manage stock.")
    return user


# ---------- CSRF ----------
def csrf_token(request: Request) -> str:
    token = request.session.get(CSRF_KEY)
    if token is None:
        token = request.session[CSRF_KEY] = secrets.token_urlsafe(32)
    return token


async def verify_csrf(request: Request) -> None:
    """Every POST form must echo the session's token (SameSite=Lax cookies are the other layer)."""
    if request.method != "POST":
        return
    sent = (await request.form()).get("csrf_token")
    expected = request.session.get(CSRF_KEY)
    if not expected or not isinstance(sent, str) or not secrets.compare_digest(sent, expected):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "This form has expired. Reload the page and try again."
        )
