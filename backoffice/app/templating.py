"""Jinja2 setup and flash messages (shown once, on the next rendered page)."""
from __future__ import annotations

from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates
from starlette.responses import Response

from app.deps import csrf_token
from app.models import User

FLASH_KEY = "flash"

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


def flash(request: Request, message: str, category: str = "success") -> None:
    request.session.setdefault(FLASH_KEY, []).append([category, message])


def pop_flashes(request: Request) -> list[list[str]]:
    return request.session.pop(FLASH_KEY, [])


templates.env.globals.update(csrf_token=csrf_token, pop_flashes=pop_flashes)


def render(
    request: Request,
    name: str,
    context: dict | None = None,
    user: User | None = None,
    status_code: int = 200,
) -> Response:
    return templates.TemplateResponse(
        request, name, {"user": user, **(context or {})}, status_code=status_code
    )
