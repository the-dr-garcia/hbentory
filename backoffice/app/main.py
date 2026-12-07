"""Backoffice web app: server-rendered pages (FastAPI + Jinja2) with a signed session cookie.

Run with:  uvicorn app.main:app --reload   (needs SESSION_SECRET and DATABASE_URL)
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.deps import LoginRequired
from app.routes import admin, auth, stock
from app.templating import render


def create_app() -> FastAPI:
    settings = get_settings()
    if not settings.session_secret:
        raise RuntimeError("SESSION_SECRET is not set: the Backoffice can't sign session cookies.")

    app = FastAPI(title="HBntory Backoffice", docs_url=None, redoc_url=None, openapi_url=None)
    # Signed (not encrypted) cookie holding only the user id, a password fingerprint
    # and the CSRF token. Starlette always marks it HttpOnly.
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret,
        session_cookie="hbntory_session",
        max_age=settings.session_max_age_s,
        same_site="lax",
        https_only=settings.session_https_only,
    )
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(stock.router)

    @app.get("/health", include_in_schema=False)
    def health() -> dict:
        return {"status": "ok"}

    @app.exception_handler(LoginRequired)
    async def login_required(request: Request, exc: LoginRequired):
        return RedirectResponse("/login", status_code=303)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request: Request, exc: RequestValidationError):
        # e.g. /stock/products?page=abc or /admin/users/abc/edit: an HTML page, not FastAPI's JSON.
        return render(
            request,
            "error.html",
            {"status": 400, "message": "That request has an invalid value. Go back and try again."},
            status_code=400,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return render(
            request,
            "error.html",
            {"status": exc.status_code, "message": exc.detail},
            status_code=exc.status_code,
        )

    return app


app = create_app()
