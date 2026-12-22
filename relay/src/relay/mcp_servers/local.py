"""Own temporary authenticated loopback MCP servers for a local evaluation suite."""

import asyncio
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn

from relay.config import Settings
from relay.mcp_servers.app import SERVER_PORTS, create_application


@asynccontextmanager
async def local_servers(settings: Settings) -> AsyncIterator[Settings]:
    """Use ephemeral ports and real HTTP, closing sockets and engines even on cancellation."""
    if settings.app_env == "production" or settings.internal_service_token is None:
        raise ValueError("Local evaluation requires development/test mode and an internal token")
    servers: list[uvicorn.Server] = []
    tasks: list[asyncio.Task[None]] = []
    sockets: list[socket.socket] = []
    urls: dict[str, str] = {}
    try:
        for name in SERVER_PORTS:
            sock = socket.socket()
            sockets.append(sock)
            sock.bind(("127.0.0.1", 0))
            sock.setblocking(False)
            server = uvicorn.Server(
                uvicorn.Config(
                    create_application(name, settings),
                    log_config=None,
                    access_log=False,
                    lifespan="on",
                    timeout_graceful_shutdown=5,
                )
            )
            servers.append(server)
            tasks.append(asyncio.create_task(server.serve(sockets=[sock])))
            urls[f"mcp_{name}_url"] = f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
        async with asyncio.timeout(30):
            while not all(server.started for server in servers):
                for task in tasks:
                    if task.done():
                        await task
                        raise RuntimeError("Local MCP server exited during startup")
                await asyncio.sleep(0.01)
        yield settings.model_copy(update=urls)
    finally:
        for server in servers:
            server.should_exit = True
        try:
            async with asyncio.timeout(15):
                await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for sock in sockets:
                sock.close()
