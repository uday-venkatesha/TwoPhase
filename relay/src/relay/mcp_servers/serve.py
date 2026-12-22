"""Run one private MCP server; separate processes mirror the planned deployment boundary."""

import argparse
import asyncio
from typing import cast

import uvicorn

from relay.config import Settings
from relay.mcp_servers.app import SERVER_PORTS, ServerName, create_application
from relay.observability.logging import configure_logging


async def main() -> None:
    """Serve only on loopback with existing structured logging and explicit resource cleanup."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", choices=list(SERVER_PORTS))
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    name = cast(ServerName, args.server)
    settings = Settings()
    configure_logging(settings)
    app = create_application(name, settings)
    await uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=args.port or SERVER_PORTS[name],
            log_config=None,
            access_log=False,
            timeout_graceful_shutdown=15,
        )
    ).serve()


if __name__ == "__main__":
    asyncio.run(main())
