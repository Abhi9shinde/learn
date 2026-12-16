from collections import defaultdict
from time import monotonic
from time import perf_counter
from uuid import uuid4

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from assistant.logging_setup import configure_logging


class RequestProtectionMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, settings):
        super().__init__(app)
        self.settings = settings
        self.requests = defaultdict(list)
        self.logger = configure_logging(settings)

    async def dispatch(self, request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        request.state.request_id = request_id
        started = perf_counter()

        content_length = request.headers.get("content-length")
        if content_length and int(content_length) > self.settings.max_request_bytes:
            return self._json_response(
                request_id,
                413,
                "request_too_large",
                "Request body is larger than the configured limit.",
            )

        client = request.client.host if request.client else "local"
        now = monotonic()
        window = self.settings.rate_limit_window_seconds
        timestamps = self.requests[client]
        timestamps[:] = [
            timestamp for timestamp in timestamps
            if now - timestamp < window
        ]
        if len(timestamps) >= self.settings.rate_limit_requests:
            return self._json_response(
                request_id,
                429,
                "rate_limit_exceeded",
                "Too many requests. Please retry later.",
            )
        timestamps.append(now)

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id

        duration = round(perf_counter() - started, 6)
        self.logger.info(
            "api.request_details "
            f"path={request.url.path} "
            f"method={request.method} "
            f"status={response.status_code} "
            f"duration_seconds={duration}",
            extra={"run_id": request_id},
        )
        return response

    def _json_response(
        self,
        request_id: str,
        status_code: int,
        code: str,
        message: str,
    ):
        response = JSONResponse(
            status_code=status_code,
            content={
                "error": {
                    "code": code,
                    "message": message,
                    "details": None,
                    "request_id": request_id,
                }
            },
        )
        response.headers["X-Request-ID"] = request_id
        return response
