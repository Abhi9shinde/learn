from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from assistant.services.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionError,
    ServiceError,
    ValidationError,
)


def error_body(
    request: Request,
    code: str,
    message: str,
    details=None,
) -> dict:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": getattr(request.state, "request_id", None),
        }
    }


async def validation_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    errors = []
    for error in exc.errors():
        errors.append(
            {
                "location": list(error["loc"]),
                "message": error["msg"],
                "type": error["type"],
            }
        )
    return JSONResponse(
        status_code=422,
        content=error_body(
            request,
            "validation_error",
            "Invalid request data.",
            errors,
        ),
    )


async def not_found_handler(
    request: Request,
    exc: NotFoundError,
) -> JSONResponse:
    return JSONResponse(
        status_code=404,
        content=error_body(request, "not_found", str(exc)),
    )


async def conflict_handler(
    request: Request,
    exc: ConflictError,
) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content=error_body(request, "conflict", str(exc)),
    )


async def validation_service_handler(
    request: Request,
    exc: ValidationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content=error_body(request, "validation_error", str(exc)),
    )


async def permission_handler(
    request: Request,
    exc: PermissionError,
) -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content=error_body(request, "permission_denied", str(exc)),
    )


async def service_error_handler(
    request: Request,
    exc: ServiceError,
) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content=error_body(
            request,
            "internal_error",
            "The application could not complete the operation.",
        ),
    )
