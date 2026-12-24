"""Serve the local gateway, optionally owning its three private loopback MCP servers."""

import argparse
import asyncio

import uvicorn

from relay.api.app import create_app
from relay.api.config import APISettings
from relay.mcp_servers.local import local_servers
from relay.observability.logging import configure_logging


async def serve(*, local: bool, port: int) -> None:
    """Bind only loopback and ignore forwarded identity headers in this development phase."""
    settings = APISettings()
    configure_logging(settings)

    async def run(config: APISettings) -> None:
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(config),
                host="127.0.0.1",
                port=port,
                log_config=None,
                access_log=False,
                proxy_headers=False,
                timeout_graceful_shutdown=10,
            )
        )
        await server.serve()

    if local:
        async with local_servers(settings) as configured:
            await run(APISettings.model_validate(configured.model_dump()))
    else:
        await run(settings)


def main() -> None:
    """Expose a free scripted default; paid backend selection remains a server setting."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-mcp", action="store_true")
    parser.add_argument("--port", type=int, default=8000)
    arguments = parser.parse_args()
    asyncio.run(serve(local=arguments.local_mcp, port=arguments.port))


if __name__ == "__main__":
    main()
