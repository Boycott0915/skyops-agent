from fastapi import FastAPI

from skyops.api.approvals import router as approvals_router
from skyops.api.auth import router as auth_router
from skyops.api.errors import register_exception_handlers
from skyops.api.health import router as health_router
from skyops.api.tasks import router as tasks_router
from skyops.core.config import get_settings
from skyops.core.errors import register_request_context
from skyops.core.logging import configure_logging
from skyops.observability.otel import configure_telemetry, instrument_fastapi


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(title=settings.app_name, version=settings.app_version)
    register_request_context(app)
    register_exception_handlers(app)
    app.include_router(health_router, prefix="/health", tags=["health"])
    app.include_router(auth_router)
    app.include_router(approvals_router)
    app.include_router(tasks_router)
    if settings.otel_enabled:
        provider = configure_telemetry(settings)
        instrument_fastapi(app, provider)
    return app


app = create_app()
