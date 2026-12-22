"""Call every tool over real loopback HTTP with the official stateless MCP client."""

import asyncio
import json
import secrets
import socket
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from pydantic import SecretStr
from sqlalchemy import select

from relay.config import Settings
from relay.db.models import AuditLog, OperationReceipt, Refund
from relay.mcp_servers.app import SERVER_PORTS, create_application
from relay.policy.loader import load_policies

pytestmark = [pytest.mark.integration, pytest.mark.concurrency, pytest.mark.asyncio]
PROJECT = Path(__file__).resolve().parents[2]


@asynccontextmanager
async def live_servers():
    """Use real sockets and independent server engines, then close every owned resource."""
    token = secrets.token_urlsafe(32)
    settings = Settings(internal_service_token=SecretStr(token), project_dir=PROJECT)
    tasks, servers, sockets, urls = [], [], [], {}
    try:
        for name in SERVER_PORTS:
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            sock.setblocking(False)
            sockets.append(sock)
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
            urls[name] = f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
        async with asyncio.timeout(30):
            while not all(server.started for server in servers):
                for task in tasks:
                    if task.done():
                        await task
                        raise AssertionError("MCP server exited during startup")
                await asyncio.sleep(0.01)
        yield urls, {"Authorization": f"Bearer {token}"}
    finally:
        for server in servers:
            server.should_exit = True
        async with asyncio.timeout(15):
            await asyncio.gather(*tasks)
        for sock in sockets:
            sock.close()


async def test_every_tool_auth_schema_replay_and_scope_over_http(bank) -> None:
    """Validate all fifteen contracts and financial effects across the real protocol boundary."""
    runtime, scope = bank
    identity = scope.model_dump()
    traffic = []

    async def record(response):
        traffic.append(
            (response.request.content, dict(response.request.headers), dict(response.headers))
        )

    async with live_servers() as (urls, headers), AsyncExitStack() as stack:
        http = await stack.enter_async_context(
            httpx2.AsyncClient(timeout=20, event_hooks={"response": [record]})
        )
        clients = {}
        for name, url in urls.items():
            for method in ("GET", "POST"):
                assert (await http.request(method, url)).status_code == 401
                assert (
                    await http.request(method, url, headers={"Authorization": "Bearer wrong"})
                ).status_code == 401
            transport_http = await stack.enter_async_context(
                httpx2.AsyncClient(headers=headers, timeout=20, event_hooks={"response": [record]})
            )
            clients[name] = await stack.enter_async_context(
                Client(streamable_http_client(url, http_client=transport_http), mode="2026-07-28")
            )
            assert clients[name].protocol_version == "2026-07-28"
            tools = (await clients[name].list_tools()).tools
            expected = {
                key
                for key, entry in load_policies(PROJECT / "policies").risk_table.tools.items()
                if entry.server == name
            }
            assert {tool.name for tool in tools} == expected
            for tool in tools:
                assert tool.description and tool.output_schema
                assert tool.input_schema["additionalProperties"] is False

        async def call(server, tool, arguments):
            result = await clients[server].call_tool(tool, arguments)
            assert not result.is_error, result
            assert result.structured_content is not None
            return result.structured_content

        assert (await call("customers", "get_customer_profile", identity))["id"] == "cus_alice"
        assert (await call("customers", "get_card_status", identity))["cards"][0]["last4"]
        await call("customers", "list_tickets", identity)
        await call(
            "customers",
            "lock_card",
            {
                **identity,
                "card_id": "card_alice",
                "reason": "customer_request",
                "idempotency_key": "mcp-lock",
            },
        )
        await call(
            "customers",
            "unlock_card",
            {**identity, "card_id": "card_alice", "idempotency_key": "mcp-unlock"},
        )
        await call(
            "customers",
            "create_handoff_ticket",
            {
                **identity,
                "summary": "Please review my account",
                "category": "account",
                "idempotency_key": "mcp-ticket",
            },
        )
        assert (await call("payments", "list_charges", identity))["charges"]
        assert (await call("payments", "get_charge", {**identity, "charge_id": "ch_alice_2"}))[
            "amount_cents"
        ] == 24000
        assert (await call("payments", "list_refunds", identity))["refunds"] == []
        assert (await call("payments", "list_fees", identity))["fees"]
        refund_args = {
            **identity,
            "charge_id": "ch_alice_2",
            "amount_cents": 1000,
            "reason": "duplicate_charge",
            "idempotency_key": "mcp-refund",
        }
        original = await call("payments", "issue_refund", refund_args)
        assert await call("payments", "issue_refund", refund_args) == original
        # A new client connection has no in-memory history of the previous write.
        retry_http = await stack.enter_async_context(
            httpx2.AsyncClient(headers=headers, timeout=20)
        )
        retry = await stack.enter_async_context(
            Client(
                streamable_http_client(urls["payments"], http_client=retry_http), mode="2026-07-28"
            )
        )
        assert (await retry.call_tool("issue_refund", refund_args)).structured_content == original
        await call(
            "payments",
            "reverse_fee",
            {**identity, "fee_id": "fee_alice", "idempotency_key": "mcp-fee"},
        )
        await call(
            "payments",
            "open_dispute",
            {
                **identity,
                "charge_id": "ch_alice_1",
                "reason": "Merchant review requested",
                "idempotency_key": "mcp-dispute",
            },
        )
        assert (await call("policies", "get_policy", {"policy_id": "P-06"}))["policy_id"] == "P-06"
        hits = (await call("policies", "search_policies", {"query": "late fee"}))["hits"]
        assert hits[0]["source"] == "late-fees.md"
        assert len(hits) <= 5 and all(hit["text"] for hit in hits)

        for amount in (True, 1.0, "1000"):
            assert (
                await clients["payments"].call_tool(
                    "issue_refund",
                    {**refund_args, "amount_cents": amount, "idempotency_key": "invalid-money"},
                )
            ).is_error
        for arguments in (
            {**identity, "charge_id": "ch_bob_1"},
            {**identity, "charge_id": "ch_alice_1", "actor_id": "usr_bob"},
            {**identity, "charge_id": "ch_alice_1", "sandbox_id": "sbx_missing"},
            {**identity, "charge_id": "ch_alice_1", "extra": "do not trust"},
        ):
            assert (await clients["payments"].call_tool("get_charge", arguments)).is_error
        assert (await clients["policies"].call_tool("search_policies", {"query": "   "})).is_error
        assert (await clients["policies"].call_tool("get_policy", {"policy_id": "P-99"})).is_error
        assert (
            await http.post(urls["payments"], headers={**headers, "Host": "evil.example"}, json={})
        ).status_code == 421
        assert (
            await http.post(
                urls["payments"], headers={**headers, "Origin": "https://evil.example"}, json={}
            )
        ).status_code == 403
        assert (
            await http.post(urls["payments"], headers=headers, content=b"x" * 65537)
        ).status_code == 413

    methods = [
        json.loads(body).get("method") for body, _, _ in traffic if body.startswith(b'{"jsonrpc"')
    ]
    assert "tools/list" in methods and "tools/call" in methods and "initialize" not in methods
    assert all(
        "mcp-session-id" not in request and "mcp-session-id" not in response
        for _, request, response in traffic
    )
    async with runtime.factory.begin() as session:
        refunds = list(
            await session.scalars(
                select(Refund).where(
                    Refund.sandbox_id == scope.sandbox_id, Refund.customer_id == scope.customer_id
                )
            )
        )
        assert len(refunds) == 1 and refunds[0].amount_cents == 1000
        audits = list(
            await session.scalars(
                select(AuditLog).where(
                    AuditLog.sandbox_id == scope.sandbox_id, AuditLog.operation == "issue_refund"
                )
            )
        )
        assert len(audits) == 1
        assert (
            await session.scalar(
                select(OperationReceipt).where(
                    OperationReceipt.sandbox_id == scope.sandbox_id,
                    OperationReceipt.idempotency_key == "invalid-money",
                )
            )
            is None
        )
