from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.core.config import get_settings
from app.core.errors import ITRError
from app.core.logging import configure_logging, get_logger
from app.storage.database import Database

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.state.settings
    configure_logging(settings.app_env)

    db = Database(settings.database_path)
    db.init_schema()
    app.state.db = db

    log.info("app_startup version=0.1.0 env=%s", settings.app_env)
    yield
    log.info("app_shutdown")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="ITR Agent",
        description="AI-powered Indian ITR filing assistant (guidance only, never files returns).",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/api/v1/openapi.json",
    )

    app.state.settings = settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["*"],
    )

    from pathlib import Path

    static_dir = Path("app/web/static") if Path("app/web/static").is_dir() else Path("static")
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    templates_dir = "app/web/templates" if Path("app/web/templates").is_dir() else "templates"
    app.templates = Jinja2Templates(directory=templates_dir)  # type: ignore[attr-defined]

    register_error_handlers(app)
    register_health(app)
    register_journey_routes(app)

    return app


def register_error_handlers(app: FastAPI) -> None:
    from fastapi import Request
    from fastapi.responses import JSONResponse
    from starlette import status

    @app.exception_handler(ITRError)
    async def handle_itr_error(request: Request, exc: ITRError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "error": {
                    "code": exc.__class__.__name__,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        log.error(
            "unhandled_exception path=%s exc_type=%s error=%s",
            request.url.path,
            type(exc).__name__,
            str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": {"code": "InternalError", "message": "An unexpected error occurred."}
            },
        )


def register_health(app: FastAPI) -> None:
    from app.api.routes.health import router as health_router

    app.include_router(health_router, prefix="/api/v1")


def register_journey_routes(app: FastAPI) -> None:
    from app.api.routes.journey import router as journey_router

    app.include_router(journey_router, prefix="/api/v1/journeys")


app = create_app()
