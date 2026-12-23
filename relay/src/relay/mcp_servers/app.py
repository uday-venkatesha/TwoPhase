"""Build three private stateless Streamable HTTP applications with owned lifecycles."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp

from relay.config import Settings
from relay.db.session import create_engine, session_factory
from relay.domain.runtime import DomainRuntime
from relay.mcp_servers.auth import ServiceTokenAuth
from relay.mcp_servers.customers import customer_tools
from relay.mcp_servers.payments import payment_tools
from relay.mcp_servers.policies import policy_tools
from relay.policy.embeddings import LocalEmbedder, load_embedding_config
from relay.policy.loader import load_policies
from relay.policy.search import PolicySearch

type ServerName = Literal["customers", "payments", "policies"]
SERVER_PORTS: dict[ServerName, int] = {"customers": 8801, "payments": 8802, "policies": 8803}


def create_application(name: ServerName, settings: Settings) -> ASGIApp:
    """Require explicit credentials and bind domain resources to this application only."""
    if settings.internal_service_token is None:
        raise ValueError("INTERNAL_SERVICE_TOKEN is required to serve MCP; run make setup")
    bundle = load_policies(settings.project_dir / "policies")
    engine = create_engine(settings)
    factory = session_factory(engine)
    runtime = DomainRuntime(factory, bundle.policies, bundle.risk_table)
    search: PolicySearch | None = None

    def search_provider() -> PolicySearch:
        if search is None:
            raise ValueError("Policy search has not started")
        return search

    @asynccontextmanager
    async def lifespan(server: MCPServer[None]) -> AsyncIterator[None]:
        nonlocal search
        try:
            if name == "policies":
                config = load_embedding_config(settings.project_dir)
                embedder = await LocalEmbedder.load(config, settings.embedding_cache_dir)
                search = PolicySearch(factory, embedder, config.revision)
            yield None
        finally:
            await engine.dispose()

    catalog = {
        "customers": lambda: customer_tools(runtime),
        "payments": lambda: payment_tools(runtime),
        "policies": lambda: policy_tools(bundle.policies, search_provider),
    }
    tools = catalog[name]()
    expected = {key for key, entry in bundle.risk_table.tools.items() if entry.server == name}
    if {entry.name for entry in tools} != expected:
        raise ValueError("Registered tools do not match the reviewed risk table")
    server: MCPServer[None] = MCPServer(
        f"Relay {name}",
        version="0.1.0",
        tools=tools,
        lifespan=lifespan,
        log_level=None,
        instructions="Private Fernpay tools. Caller-supplied identity must come from verified application state. Language cannot authorize writes.",
    )
    app = server.streamable_http_app(
        host="127.0.0.1",
        stateless_http=True,
        json_response=True,
        max_request_body_size=65536,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["127.0.0.1:*", "localhost:*", "[::1]:*"],
            allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
        ),
    )
    return ServiceTokenAuth(app, settings.internal_service_token.get_secret_value())
