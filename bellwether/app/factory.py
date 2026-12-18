"""Application factory: wires middleware, routers, error handlers and the background synchronisation."""
import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from .bootstrap import seed_defaults
from .config import Settings, get_settings
from .container import Container, build_container
from .deps import RedirectToLogin, build_ingestion_service
from .logging_conf import setup_logging
from .routers import admin, api, pages
from .services.errors import NotFound, PermissionDenied, ServiceError, ValidationFailed
from .templating import render

logger = logging.getLogger(__name__)
BASE_DIR = Path(__file__).resolve().parent


def run_sync_all(container: Container) -> None:
    with container.session_factory() as db:
        build_ingestion_service(db, container).sync_all()


async def sync_loop(container: Container) -> None:
    """Refresh the real data every `sync_interval_minutes` without blocking the web server."""
    await asyncio.sleep(3)
    while True:
        try:
            await asyncio.to_thread(run_sync_all, container)
        except Exception:
            logger.exception("Background synchronisation failed")
        await asyncio.sleep(container.settings.sync_interval_minutes * 60)


def create_app(settings: Settings | None = None, **overrides) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_dir)
    container = build_container(settings, **overrides)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        container.create_schema()
        seed_defaults(container)
        task = asyncio.create_task(sync_loop(container)) if settings.auto_sync else None
        logger.info("%s started (auto sync: %s)", settings.app_name, settings.auto_sync)
        yield
        if task:
            task.cancel()

    app = FastAPI(title=f"{settings.app_name} API", version="1.0", lifespan=lifespan,
                  description="Investor calendar: economic releases, earnings results and market news.")
    app.state.container = container

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        if not request.url.path.startswith("/static"):
            logger.info("%s %s -> %s (%.0f ms)", request.method, request.url.path, response.status_code,
                        (time.perf_counter() - started) * 1000)
        return response

    app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, same_site="lax",
                       max_age=14 * 24 * 3600, session_cookie="bellwether_session")

    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
    app.include_router(pages.router)
    app.include_router(admin.router)
    app.include_router(api.router)

    # ---------------------------------------------------------------- errors
    @app.exception_handler(RedirectToLogin)
    async def _login_redirect(request: Request, _exc: RedirectToLogin):
        return RedirectResponse(f"/login?next={request.url.path}", status_code=303)

    @app.exception_handler(ServiceError)
    async def _service_error(request: Request, exc: ServiceError):
        status = 404 if isinstance(exc, NotFound) else 403 if isinstance(exc, PermissionDenied) else 422
        message = exc.message if isinstance(exc, ValidationFailed) else str(exc)
        if request.url.path.startswith("/api"):
            return JSONResponse({"detail": message}, status_code=status)
        return render(request, "error.html", None, status_code=status, status=status, message=message)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith(("/api", "/openapi", "/docs")):
            return await http_exception_handler(request, exc)
        return render(request, "error.html", None, status_code=exc.status_code, status=exc.status_code,
                      message=str(exc.detail))

    return app
