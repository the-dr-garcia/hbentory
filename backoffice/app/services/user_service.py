"""User rules: login, and user management by the admin.

Only common (branch) users are created here: the single admin comes from the
seed, and the DB refuses a second one anyway (partial unique index).

Like stock_service, functions flush but never commit: the caller owns the transaction.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from functools import cache

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models import Branch, User, UserRole
from app.security import hash_password, needs_rehash, verify_password

USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,49}$")
MIN_PASSWORD_LENGTH = 8


# ---------- errors ----------
class UserError(Exception):
    """Base class for every user rule violation."""


class InvalidUsername(UserError):
    pass


class UsernameTaken(UserError):
    pass


class WeakPassword(UserError):
    pass


class BranchNotFound(UserError):
    pass


class UserNotFound(UserError):
    pass


class NotAllowed(UserError):
    pass


# ---------- input validation ----------
def normalize_username(username: object) -> str:
    if not isinstance(username, str):
        raise InvalidUsername("Username is required.")
    username = username.strip().lower()
    if not USERNAME_PATTERN.fullmatch(username):
        raise InvalidUsername(
            "Username must be 3-50 characters: letters, digits, '.', '_' or '-'."
        )
    return username


def validate_password(password: object) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise WeakPassword(f"Password must have at least {MIN_PASSWORD_LENGTH} characters.")
    return password


def _require_branch(session: Session, branch_id: object) -> int:
    try:
        branch_id = int(branch_id)  # form values arrive as strings
    except (TypeError, ValueError):
        raise BranchNotFound("Choose a branch for the user.") from None
    if session.get(Branch, branch_id) is None:
        raise BranchNotFound(f"Branch {branch_id} does not exist.")
    return branch_id


def _ensure_username_free(session: Session, username: str, exclude_id: int | None = None) -> None:
    # Case-insensitive, and deleted users keep their name (see docs/01).
    stmt = select(User.id).where(func.lower(User.username) == username)
    if exclude_id is not None:
        stmt = stmt.where(User.id != exclude_id)
    if session.scalars(stmt).first() is not None:
        raise UsernameTaken(f"The username '{username}' is already taken.")


def _flush(session: Session, username: str) -> None:
    try:
        session.flush()
    except IntegrityError as exc:  # lost a race against another insert
        raise UsernameTaken(f"The username '{username}' is already taken.") from exc


# ---------- login ----------
@cache
def _dummy_hash() -> str:
    return hash_password("timing-equalizer")


def authenticate(session: Session, username: str, password: str) -> User | None:
    """The active user with these credentials, or None. Deleted users can't log in."""
    user = session.scalars(
        select(User).where(func.lower(User.username) == username.strip().lower())
    ).one_or_none()
    if user is None:
        # Same hashing cost as a wrong password, so timing doesn't reveal usernames.
        verify_password(password, _dummy_hash())
        return None
    if not verify_password(password, user.password_hash) or not user.is_active:
        return None
    if needs_rehash(user.password_hash):
        # The plain password is only known right now, so this is when an old hash can be upgraded.
        user.password_hash = hash_password(password)
        session.flush()
    return user


# ---------- management (admin only) ----------
def _require_admin(actor: User) -> None:
    """Second layer behind the routes' require_admin, like stock_service.branch_of:
    any caller of the functions that change users must be the active admin."""
    if not actor.is_active or not actor.is_admin:
        raise NotAllowed("Only the administrator can manage users.")


def list_branches(session: Session) -> list[Branch]:
    return list(session.scalars(select(Branch).order_by(Branch.code)))


def list_users(session: Session, include_deleted: bool = False) -> list[User]:
    stmt = select(User).options(selectinload(User.branch)).order_by(User.role, User.username)
    if not include_deleted:
        stmt = stmt.where(User.deleted_at.is_(None))
    return list(session.scalars(stmt))


def get_user(session: Session, user_id: int) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise UserNotFound(f"User {user_id} does not exist.")
    return user


def create_user(
    session: Session, actor: User, username: object, password: object, branch_id: object
) -> User:
    _require_admin(actor)
    username = normalize_username(username)
    password = validate_password(password)
    branch_id = _require_branch(session, branch_id)
    _ensure_username_free(session, username)
    user = User(
        username=username,
        password_hash=hash_password(password),
        role=UserRole.COMMON,
        branch_id=branch_id,
    )
    session.add(user)
    _flush(session, username)
    return user


def update_user(
    session: Session,
    actor: User,
    user_id: int,
    username: object,
    branch_id: object = None,
    new_password: str | None = None,
) -> User:
    """Change a user's username, branch and (when given) password."""
    _require_admin(actor)
    user = get_user(session, user_id)
    if not user.is_active:
        raise NotAllowed("Deleted users can't be modified.")
    username = normalize_username(username)
    if user.role == UserRole.COMMON:
        branch_id = _require_branch(session, branch_id)
    elif branch_id not in (None, ""):
        raise NotAllowed("The administrator can't be assigned to a branch.")
    if new_password:
        validate_password(new_password)
    if username != user.username:
        _ensure_username_free(session, username, exclude_id=user.id)

    user.username = username
    if user.role == UserRole.COMMON:
        user.branch_id = branch_id
    if new_password:
        user.password_hash = hash_password(new_password)
    _flush(session, username)
    return user


def soft_delete_user(session: Session, actor: User, user_id: int) -> User:
    _require_admin(actor)
    user = get_user(session, user_id)
    if user.is_admin:
        raise NotAllowed("The administrator can't be deleted.")
    if not user.is_active:
        raise NotAllowed(f"User '{user.username}' is already deleted.")
    user.deleted_at = datetime.now(timezone.utc)  # the row stays; see docs/01
    session.flush()
    return user
