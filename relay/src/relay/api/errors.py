"""Return stable public error envelopes without rejected inputs or exception payloads."""

from fastapi.responses import JSONResponse


class APIError(Exception):
    """Carry only a deliberate public status, code and safe message."""

    def __init__(
        self, status: int, code: str, message: str, *, retry_after: int | None = None
    ) -> None:
        """Keep internal errors out of the HTTP response contract."""
        super().__init__(message)
        self.status, self.code, self.message, self.retry_after = status, code, message, retry_after


def error_response(error: APIError, request_id: str) -> JSONResponse:
    """Preserve authentication and retry headers with the same JSON body shape."""
    headers = {"X-Request-ID": request_id, "Cache-Control": "no-store"}
    if error.status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if error.retry_after is not None:
        headers["Retry-After"] = str(error.retry_after)
    return JSONResponse(
        {"error": {"code": error.code, "message": error.message, "request_id": request_id}},
        status_code=error.status,
        headers=headers,
    )
