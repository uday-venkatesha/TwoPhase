"""Require an internal bearer credential on every HTTP entry to the MCP application."""

from hmac import compare_digest

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class ServiceTokenAuth:
    """Authenticate before protocol parsing, including discovery and invalid requests."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        """Keep the credential out of URLs, tool arguments and exception messages."""
        self.app = app
        self._token = token.encode("ascii")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Reject absent, wrong, malformed or ambiguous Authorization headers uniformly."""
        if scope["type"] == "http":
            headers = [
                value for key, value in scope.get("headers", []) if key.lower() == b"authorization"
            ]
            scheme, separator, credential = (
                headers[0].partition(b" ") if len(headers) == 1 else (b"", b"", b"")
            )
            if (
                scheme.lower() != b"bearer"
                or not separator
                or not compare_digest(credential, self._token)
            ):
                await JSONResponse(
                    {"error": "unauthorized"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
                )(scope, receive, send)
                return
        await self.app(scope, receive, send)
