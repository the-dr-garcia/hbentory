"""User management. Every route here requires the admin."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.deps import get_db, require_admin, start_session, verify_csrf
from app.models import User
from app.services import user_service
from app.services.user_service import UserError, UserNotFound
from app.templating import flash, render

router = APIRouter(prefix="/admin", dependencies=[Depends(verify_csrf), Depends(require_admin)])

USERS_URL = "/admin/users"


def _get_user_or_404(db: Session, user_id: int) -> User:
    try:
        return user_service.get_user(db, user_id)
    except UserNotFound:
        raise HTTPException(404, "That user does not exist.") from None


def _form_page(request, db, admin, *, target=None, values=None, error=None, status_code=200):
    return render(
        request,
        "admin/user_form.html",
        {
            "target": target,
            "values": values or {},
            "branches": user_service.list_branches(db),
            "error": error,
        },
        user=admin,
        status_code=status_code,
    )


@router.get("/users")
def list_users(
    request: Request,
    show_deleted: bool = False,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    users = user_service.list_users(db, include_deleted=show_deleted)
    return render(
        request, "admin/users.html", {"users": users, "show_deleted": show_deleted}, user=admin
    )


@router.get("/users/new")
def new_user_form(
    request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    return _form_page(request, db, admin)


@router.post("/users/new")
def create_user(
    request: Request,
    username: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    branch_id: Annotated[str, Form()] = "",
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        user = user_service.create_user(db, admin, username, password, branch_id)
        db.commit()
    except UserError as exc:
        db.rollback()
        values = {"username": username, "branch_id": branch_id}
        return _form_page(request, db, admin, values=values, error=str(exc), status_code=400)
    flash(request, f"User '{user.username}' created in {user.branch.name}.")
    return RedirectResponse(USERS_URL, status_code=303)


@router.get("/users/{user_id}/edit")
def edit_user_form(
    request: Request,
    user_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = _get_user_or_404(db, user_id)
    if not target.is_active:
        flash(request, "Deleted users can't be modified.", "error")
        return RedirectResponse(USERS_URL, status_code=303)
    values = {"username": target.username, "branch_id": str(target.branch_id or "")}
    return _form_page(request, db, admin, target=target, values=values)


@router.post("/users/{user_id}/edit")
def edit_user(
    request: Request,
    user_id: int,
    username: Annotated[str, Form()] = "",
    branch_id: Annotated[str, Form()] = "",
    new_password: Annotated[str, Form()] = "",
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = _get_user_or_404(db, user_id)
    try:
        user_service.update_user(db, admin, user_id, username, branch_id, new_password or None)
        db.commit()
    except UserError as exc:
        db.rollback()
        values = {"username": username, "branch_id": branch_id}
        return _form_page(
            request, db, admin, target=target, values=values, error=str(exc), status_code=400
        )
    if target.id == admin.id and new_password:
        start_session(request, admin)  # keep the admin logged in after changing their own password
    flash(request, f"User '{target.username}' updated.")
    return RedirectResponse(USERS_URL, status_code=303)


@router.post("/users/{user_id}/delete")
def delete_user(
    request: Request,
    user_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    _get_user_or_404(db, user_id)
    try:
        user = user_service.soft_delete_user(db, admin, user_id)
        db.commit()
    except UserError as exc:
        db.rollback()
        flash(request, str(exc), "error")
    else:
        flash(request, f"User '{user.username}' deleted. Their record is kept.")
    return RedirectResponse(USERS_URL, status_code=303)
