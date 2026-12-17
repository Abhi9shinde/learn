from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from assistant.api.errors import (
    conflict_handler,
    not_found_handler,
    permission_handler,
    service_error_handler,
    validation_handler,
    validation_service_handler,
)
from assistant.api.middleware import RequestProtectionMiddleware
from assistant.api.routers.events import router as events_router
from assistant.api.routers.files import router as files_router
from assistant.api.routers.history import router as history_router
from assistant.api.routers.jobs import router as jobs_router
from assistant.api.routers.notes import router as notes_router
from assistant.api.routers.tasks import router as tasks_router
from assistant.api.routers.llm import router as llm_router
from assistant.api.routers.llm_chat import router as llm_chat_router
from assistant.api.routers.llm_usage import router as llm_usage_router
from assistant.config import Settings
from assistant.db.engine import create_database_engine
from assistant.db.session import create_session_factory
from assistant.services.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionError,
    ServiceError,
    ValidationError,
)
from assistant.services.hooks import HookManager
from assistant.services.job_worker import JobHandler, JobWorker


async def http_exception_handler(request, exc: HTTPException):
    code = "http_error"
    message = str(exc.detail)
    status_code = exc.status_code
    if status_code == 401:
        code = "authentication_required"
    elif status_code == 503:
        code = "authentication_not_configured"
    elif status_code == 409:
        code = "idempotency_conflict"
    elif status_code == 400:
        code = "bad_request"

    return JSONResponse(
        status_code=status_code,
        headers=exc.headers,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": None,
                "request_id": getattr(request.state, "request_id", None),
            }
        },
    )


async def unexpected_error_handler(request, exc):
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "The application could not complete the operation.",
                "details": None,
                "request_id": getattr(request.state, "request_id", None),
            }
        },
    )


def create_app(
    *,
    settings: Settings | None = None,
    engine=None,
    job_handlers: dict[str, JobHandler] | None = None,
) -> FastAPI:
    settings = settings or Settings.from_sources()

    owns_engine = engine is None
    if engine is None:
        engine = create_database_engine(settings.data_dir / "assistant.db")
    session_factory = create_session_factory(engine)
    job_worker = JobWorker(
        session_factory,
        handlers=job_handlers,
        settings=settings,
        max_concurrent=settings.job_worker_concurrency,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            await job_worker.start()
            yield
        finally:
            await job_worker.stop()
            if owns_engine:
                await engine.dispose()

    app = FastAPI(
        title=settings.app_name,
        version="1.0",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.hooks = HookManager(settings)
    app.state.job_worker = job_worker
    app.add_middleware(RequestProtectionMiddleware, settings=settings)

    app.add_exception_handler(RequestValidationError, validation_handler)
    app.add_exception_handler(NotFoundError, not_found_handler)
    app.add_exception_handler(ConflictError, conflict_handler)
    app.add_exception_handler(ValidationError, validation_service_handler)
    app.add_exception_handler(PermissionError, permission_handler)
    app.add_exception_handler(ServiceError, service_error_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unexpected_error_handler)

    @app.get("/api/v1/health", tags=["system"])
    async def health():
        return {"status": "ok", "api_version": "v1"}

    app.include_router(tasks_router, prefix="/api/v1")
    app.include_router(notes_router, prefix="/api/v1")
    app.include_router(events_router, prefix="/api/v1")
    app.include_router(files_router, prefix="/api/v1")
    app.include_router(history_router, prefix="/api/v1")
    app.include_router(jobs_router, prefix="/api/v1")
    app.include_router(llm_router, prefix="/api/v1")
    app.include_router(llm_chat_router, prefix="/api/v1")
    app.include_router(llm_usage_router, prefix="/api/v1")
    return app
