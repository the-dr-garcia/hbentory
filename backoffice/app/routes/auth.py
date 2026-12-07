"""Login, logout, and the home redirect (admin -> users, branch user -> stock)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.deps import get_db, get_optional_user, start_session, verify_csrf
from app.models import User
from app.services import user_service
from app.templating import flash, render

router = APIRouter(dependencies=[Depends(verify_csrf)])


def home_for(user: User) -> str:
    return "/admin/users" if user.is_admin else "/stock"


@router.get("/")
def home(user: User | None = Depends(get_optional_user)):
    return RedirectResponse(home_for(user) if user else "/login", status_code=303)


@router.get("/login")
def login_form(request: Request, user: User | None = Depends(get_optional_user)):
    if user is not None:
        return RedirectResponse(home_for(user), status_code=303)
    return render(request, "login.html")


@router.post("/login")
def login(
    request: Request,
    username: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
):
    user = user_service.authenticate(db, username, password)
    if user is None:
        # One message for every failure, so it doesn't reveal which usernames exist.
        return render(
            request,
            "login.html",
            {"error": "Invalid username or password.", "username": username},
            status_code=401,
        )
    db.commit()  # persists a hash upgraded during authenticate()
    start_session(request, user)
    return RedirectResponse(home_for(user), status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    flash(request, "You have been logged out.")
    return RedirectResponse("/login", status_code=303)
