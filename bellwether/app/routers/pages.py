"""Public HTML pages (MVC controllers) and the sign-in / registration forms."""
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from ..deps import check_csrf, get_auth_service, get_optional_user, get_plan_service
from ..models import User
from ..services.auth import AuthService
from ..services.errors import ValidationFailed
from ..services.plans import PlanService
from ..templating import flash, render

router = APIRouter(include_in_schema=False)


def safe_next(target: str | None) -> str:
    """Only allow redirects to paths on this site."""
    if target and target.startswith("/") and not urlparse(target).netloc and not target.startswith("//"):
        return target
    return "/"


@router.get("/")
def calendar_page(request: Request, user: User | None = Depends(get_optional_user)):
    return render(request, "calendar.html", user, active="calendar")


@router.get("/earnings")
def earnings_page(request: Request, user: User | None = Depends(get_optional_user)):
    return render(request, "earnings.html", user, active="earnings")


@router.get("/news")
def news_page(request: Request, user: User | None = Depends(get_optional_user)):
    return render(request, "news.html", user, active="news")


@router.get("/plans")
def plans_page(request: Request, user: User | None = Depends(get_optional_user),
               plans: PlanService = Depends(get_plan_service)):
    return render(request, "plans.html", user, active="plans", plans=plans.list_plans())


@router.get("/login")
def login_form(request: Request, next: str = "/", user: User | None = Depends(get_optional_user)):
    return render(request, "login.html", user, active="login", next=safe_next(next), error=None, email="")


@router.post("/login")
async def login_submit(request: Request, auth: AuthService = Depends(get_auth_service)):
    form = await request.form()
    check_csrf(request, form.get("csrf_token"))
    email, password, target = form.get("email", ""), form.get("password", ""), safe_next(form.get("next"))
    user = auth.authenticate(email, password)
    if user is None:
        return render(request, "login.html", None, status_code=401, active="login", next=target,
                      error="Email or password is not correct.", email=email)
    request.session.clear()
    request.session["user_id"] = user.id
    return RedirectResponse("/admin" if user.is_admin and target == "/" else target, status_code=303)


@router.get("/register")
def register_form(request: Request, user: User | None = Depends(get_optional_user)):
    return render(request, "register.html", user, active="login", error=None, email="", full_name="")


@router.post("/register")
async def register_submit(request: Request, auth: AuthService = Depends(get_auth_service)):
    form = await request.form()
    check_csrf(request, form.get("csrf_token"))
    try:
        user = auth.register(form.get("email", ""), form.get("password", ""), form.get("full_name", ""))
    except ValidationFailed as exc:
        return render(request, "register.html", None, status_code=422, active="login", error=exc.message,
                      email=form.get("email", ""), full_name=form.get("full_name", ""))
    request.session.clear()
    request.session["user_id"] = user.id
    flash(request, "Welcome! Your account is ready. Choose a plan below.")
    return RedirectResponse("/plans", status_code=303)


@router.post("/logout")
async def logout(request: Request):
    form = await request.form()
    check_csrf(request, form.get("csrf_token"))
    request.session.clear()
    return RedirectResponse("/", status_code=303)
