"""Discover private MCP tools and inject identity only at the execution boundary."""

import asyncio
import json
from contextlib import AsyncExitStack
from copy import deepcopy

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from pydantic import TypeAdapter

from relay.config import Settings
from relay.domain.types import CustomerScope
from relay.llm.types import JsonObject, ToolCall, ToolDefinition
from relay.policy.loader import load_policies

HIDDEN_FIELDS = frozenset({"customer_id", "sandbox_id", "actor_id", "idempotency_key"})
_OBJECT = TypeAdapter(JsonObject)


def public_schema(schema: JsonObject) -> JsonObject:
    """Remove trusted context from both properties and required fields, without mutating MCP data."""
    result = deepcopy(schema)
    properties = result.get("properties")
    if not isinstance(properties, dict):
        raise ValueError("MCP input schema must be an object with properties")
    for name in HIDDEN_FIELDS:
        properties.pop(name, None)
    required = result.get("required", [])
    if not isinstance(required, list):
        raise ValueError("MCP input schema has invalid required fields")
    result["required"] = [
        name for name in required if isinstance(name, str) and name not in HIDDEN_FIELDS
    ]
    result["additionalProperties"] = False
    return result


class ToolCatalog:
    """Own authenticated clients and dispatch only the reviewed catalog's exact tool names."""

    def __init__(self, settings: Settings, timeout_seconds: int) -> None:
        """Keep the token in HTTP headers only; do not persist it in state or schemas."""
        self.settings, self.timeout = settings, timeout_seconds
        self._stack = AsyncExitStack()
        self._clients: dict[str, Client] = {}
        self._internal: dict[str, JsonObject] = {}
        self.definitions: list[ToolDefinition] = []

    async def __aenter__(self) -> "ToolCatalog":
        """Fail startup if a server's actual tools differ from the reviewed risk table."""
        if self.settings.internal_service_token is None:
            raise ValueError("INTERNAL_SERVICE_TOKEN is required; run make setup")
        urls = {
            "customers": self.settings.mcp_customers_url,
            "payments": self.settings.mcp_payments_url,
            "policies": self.settings.mcp_policies_url,
        }
        expected = load_policies(self.settings.project_dir / "policies").risk_table.tools
        try:
            for server, url in urls.items():
                http = await self._stack.enter_async_context(
                    httpx2.AsyncClient(
                        headers={
                            "Authorization": f"Bearer {self.settings.internal_service_token.get_secret_value()}"
                        },
                        timeout=self.timeout,
                        follow_redirects=False,
                    )
                )
                client = await self._stack.enter_async_context(
                    Client(
                        streamable_http_client(url, http_client=http),
                        mode="2026-07-28",
                        read_timeout_seconds=self.timeout,
                    )
                )
                async with asyncio.timeout(self.timeout):
                    tools = (await client.list_tools()).tools
                if {tool.name for tool in tools} != {
                    name for name, entry in expected.items() if entry.server == server
                }:
                    raise ValueError("MCP tool discovery differs from the reviewed risk table")
                for tool in tools:
                    schema = _OBJECT.validate_python(tool.input_schema)
                    self._clients[tool.name], self._internal[tool.name] = client, schema
                    self.definitions.append(
                        ToolDefinition(
                            name=tool.name,
                            description=tool.description or "",
                            parameters=public_schema(schema),
                        )
                    )
            return self
        except BaseException:
            await self._stack.aclose()
            raise

    async def __aexit__(self, *args: object) -> None:
        """Close every client and HTTP connection, including partial startup failures."""
        await self._stack.aclose()

    async def call(self, call: ToolCall, scope: CustomerScope, retry_key: str) -> JsonObject:
        """Reject attempted identity injection; the remote service validates remaining fields."""
        if call.name not in self._clients:
            return {"error": "unknown_tool"}
        if HIDDEN_FIELDS.intersection(call.arguments):
            return {"error": "trusted_context_argument_forbidden"}
        arguments = dict(call.arguments)
        properties = self._internal[call.name]["properties"]
        assert isinstance(properties, dict)
        for name, value in scope.model_dump().items():
            if name in properties:
                arguments[name] = value
        if "idempotency_key" in properties:
            arguments["idempotency_key"] = retry_key
        # A transport failure must raise: checkpoint replay then reuses the same retry key.
        async with asyncio.timeout(self.timeout):
            result = await self._clients[call.name].call_tool(call.name, arguments)
        if result.is_error:
            # Business error text can inform the next proposal, but credentials never appear here.
            return {
                "error": "tool_rejected",
                "details": " ".join(item.text for item in result.content if item.type == "text")[
                    :2000
                ],
            }
        if result.structured_content is None:
            raise ValueError("MCP tool omitted its typed structured result")
        content = _OBJECT.validate_python(result.structured_content)
        return {name: value for name, value in content.items() if name not in HIDDEN_FIELDS}


def tool_output(call: ToolCall, result: JsonObject) -> JsonObject:
    """Link every result to its provider call ID using the Responses API continuation format."""
    return {
        "type": "function_call_output",
        "call_id": call.call_id,
        "output": json.dumps(result, ensure_ascii=False),
    }
