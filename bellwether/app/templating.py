"""Jinja2 setup and a helper that adds the common context (current user, CSRF token, flash messages)."""
import datetime as dt
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates

from .deps import csrf_token

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def cell(row, path: str):
    """Resolve 'source.name' style paths for the admin tables."""
    value = row
    for part in path.split("."):
        value = getattr(value, part, None)
        if value is None:
            return ""
    return value


def fmt_cell(value) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, dt.datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


templates.env.globals["cell"] = cell
templates.env.globals["fmt_cell"] = fmt_cell
templates.env.globals["nowrap"] = lambda v: "white-space:nowrap" if isinstance(v, (dt.datetime, dt.date)) else ""

from .admin_resources import RESOURCES  # noqa: E402

templates.env.globals["ADMIN_RESOURCES"] = list(RESOURCES.values())


def flash(request: Request, message: str, level: str = "ok") -> None:
    request.session.setdefault("flash", []).append({"text": message, "level": level})


def render(request: Request, name: str, user=None, status_code: int = 200, **context):
    context.update(
        user=user,
        csrf=csrf_token(request),
        flash_messages=request.session.pop("flash", []),
        app_name=request.app.state.container.settings.app_name,
        active=context.get("active", ""),
    )
    return templates.TemplateResponse(request, name, context, status_code=status_code)
