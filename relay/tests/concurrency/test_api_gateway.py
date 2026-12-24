"""Exercise gateway acceptance over real HTTP, Postgres, Redis and private MCP servers."""

import asyncio
import json
import secrets
import socket
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx2
import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, select

from relay.agent.threads import ThreadStore
from relay.api.app import create_app
from relay.api.auth import Tokens
from relay.api.config import APISettings
from relay.api.errors import APIError
from relay.api.rate_limit import Bucket
from relay.api.runtime import Runtime
from relay.db.models import (
    AuditLog,
    ConfirmationRequest,
    Message,
    OperationReceipt,
    Refund,
    ResumeJob,
    Run,
    RunEvent,
    Sandbox,
    User,
)
from relay.db.sandboxes import seed_template
from relay.db.session import create_engine, session_factory
from relay.domain.errors import DomainError
from relay.mcp_servers.local import local_servers

pytestmark = [pytest.mark.integration, pytest.mark.concurrency, pytest.mark.asyncio]
PROJECT = Path(__file__).resolve().parents[2]


@asynccontextmanager
async def gateway(tmp_path, **overrides):
    """Own a real listening API and clean only the sandboxes and Redis namespace created here."""
    import uvicorn

    settings = APISettings(
        _env_file=None,
        **{
            **APISettings().model_dump(),
            "app_env": "test",
            "api_backend": "fake",
            "api_signing_key": SecretStr(secrets.token_urlsafe(48)),
            "internal_service_token": SecretStr(secrets.token_urlsafe(48)),
            "openai_api_key": None,
            "langfuse_public_key": None,
            "langfuse_secret_key": None,
            "project_dir": PROJECT,
            "trace_dir": tmp_path / "traces",
            "api_rate_namespace": "relay:test:" + uuid4().hex,
            "api_ip_per_minute": 10000,
            "api_ip_burst": 1000,
            "api_user_per_minute": 10000,
            "api_user_burst": 1000,
            "api_message_per_minute": 1000,
            "api_message_burst": 100,
            "api_sandbox_per_minute": 100,
            "api_sandbox_burst": 100,
            "api_poll_seconds": 0.05,
            **overrides,
        },
    )
    engine = create_engine(settings)
    factory = session_factory(engine)
    async with factory.begin() as session:
        await seed_template(session)
    created = []

    async def remember(response):
        if response.request.url.path == "/api/sandboxes" and response.status_code == 201:
            await response.aread()
            created.append(response.json()["sandbox_id"])

    try:
        async with local_servers(settings) as local:
            app = create_app(APISettings.model_validate(local.model_dump()))
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            sock.setblocking(False)
            server = uvicorn.Server(
                uvicorn.Config(
                    app,
                    log_config=None,
                    access_log=False,
                    proxy_headers=False,
                    lifespan="on",
                    timeout_graceful_shutdown=2,
                )
            )
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(10):
                    while not server.started:
                        if task.done():
                            await task
                            raise AssertionError("API did not start")
                        await asyncio.sleep(0.01)
                async with httpx2.AsyncClient(
                    base_url=f"http://127.0.0.1:{sock.getsockname()[1]}",
                    timeout=30,
                    event_hooks={"response": [remember]},
                ) as client:
                    yield client, app.state, factory, settings
            finally:
                server.should_exit = True
                async with asyncio.timeout(15):
                    await task
                sock.close()
                async with app.state.limiter.redis as redis:
                    keys = [
                        key async for key in redis.scan_iter(settings.api_rate_namespace + ":*")
                    ]
                    if keys:
                        await redis.delete(*keys)
    finally:
        async with factory.begin() as session:
            await session.execute(delete(Sandbox).where(Sandbox.sandbox_id.in_(created)))
        await engine.dispose()


def headers(token, key=None):
    """Keep bearer credentials out of URLs, files and test diagnostics."""
    result = {"Authorization": "Bearer " + token}
    if key:
        result["Idempotency-Key"] = key
    return result


async def demo(client):
    """Provision a private fictional bank over the actual public bootstrap route."""
    response = await client.post("/api/sandboxes", json={})
    assert response.status_code == 201
    result = response.json()
    assert set(result["tokens"]) == {"customer", "approver", "supervisor"}
    return result


async def thread(client, token):
    """Create a customer-owned conversation with an exact replay key."""
    response = await client.post("/api/threads", json={}, headers=headers(token, "thread"))
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def send(client, token, thread_id, key, text, attachments=None):
    """Accept input through HTTP rather than invoking the graph in the test."""
    response = await client.post(
        f"/api/threads/{thread_id}/messages",
        headers=headers(token, key),
        json={"text": text, "attachments": attachments or []},
    )
    assert response.status_code == 202, response.text
    return response.json()["id"]


async def wait_status(client, token, run_id, wanted):
    """Bound the wait and fail immediately on an unexpected execution failure."""
    async with asyncio.timeout(30):
        while True:
            response = await client.get(f"/api/runs/{run_id}", headers=headers(token))
            assert response.status_code == 200, response.text
            state = response.json()
            if state["status"] == wanted:
                return state
            assert state["status"] != "failed", state
            await asyncio.sleep(0.1)


async def read_events(response, *, stop_kind=None):
    """Decode SSE framing without assuming TCP chunks match application events."""
    assert response.status_code == 200
    result, event = [], {}
    async for line in response.aiter_lines():
        if not line and event:
            result.append(event)
            if event.get("event") == stop_kind:
                break
            event = {}
        elif ": " in line:
            name, value = line.split(": ", 1)
            event[name] = value
    return result


async def test_http_refund_flow_isolation_and_lossless_sse(tmp_path):
    """Stream, disconnect, confirm and approve; reconnect and compare every committed event."""
    async with gateway(tmp_path) as (client, state, factory, settings):
        first, foreign = await demo(client), await demo(client)
        customer, approver = first["tokens"]["customer"], first["tokens"]["approver"]
        foreign_customer = foreign["tokens"]["customer"]
        thread_id = await thread(client, customer)
        assert await thread(client, customer) == thread_id
        first_run = await send(
            client,
            customer,
            thread_id,
            "first",
            "I was charged twice at Corner Cafe.",
            ["PRIVATE_ATTACHMENT_MARKER"],
        )
        await wait_status(client, customer, first_run, "complete")
        run_id = await send(client, customer, thread_id, "second", "Yes, refund the duplicate.")
        async with client.stream(
            "GET", f"/api/runs/{run_id}/events", headers=headers(customer)
        ) as response:
            initial = await read_events(response, stop_kind="run.awaiting_confirmation")
        assert initial[0]["event"] == "run.queued"
        cursor = initial[-1]["id"]
        waiting = await wait_status(client, customer, run_id, "awaiting_confirmation")
        confirmation_id = waiting["waiting_id"]
        control = await client.get(
            f"/api/confirmations/{confirmation_id}", headers=headers(customer)
        )
        assert control.status_code == 200 and control.json()["amount_cents"] == 24000
        async with factory() as session:
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(Refund)
                    .where(
                        Refund.sandbox_id == first["sandbox_id"], Refund.charge_id == "ch_alice_2"
                    )
                )
                == 0
            )
        for route in (
            f"/api/threads/{thread_id}",
            f"/api/threads/{thread_id}/messages",
            f"/api/runs/{run_id}",
            f"/api/runs/{run_id}/events",
            f"/api/confirmations/{confirmation_id}",
        ):
            response = await client.get(route, headers=headers(foreign_customer))
            assert response.status_code == 404, response.text
        assert (await client.get("/api/approvals", headers=headers(customer))).status_code == 403
        assert (
            await client.get("/api/admin/metrics", headers=headers(approver))
        ).status_code == 403
        for _ in range(2):
            response = await client.post(
                f"/api/confirmations/{confirmation_id}",
                json={"accepted": True},
                headers=headers(customer),
            )
            assert response.status_code == 202, response.text
        waiting = await wait_status(client, customer, run_id, "awaiting_approval")
        approval_id = waiting["waiting_id"]
        assert (
            await client.get(
                f"/api/approvals/{approval_id}", headers=headers(foreign["tokens"]["approver"])
            )
        ).status_code == 404
        queue = await client.get("/api/approvals", headers=headers(approver))
        assert queue.status_code == 200 and queue.json()[0]["id"] == approval_id
        for _ in range(2):
            response = await client.post(
                f"/api/approvals/{approval_id}/decision",
                json={"approved": True, "note": "Verified duplicate charge."},
                headers=headers(approver),
            )
            assert response.status_code == 202, response.text
        final = await wait_status(client, customer, run_id, "complete")
        assert "$240" in final["output"]
        async with client.stream(
            "GET",
            f"/api/runs/{run_id}/events",
            headers={**headers(customer), "Last-Event-ID": cursor},
        ) as response:
            replay = await read_events(response)
        combined = initial + replay
        assert [int(event["id"].split(":")[1]) for event in combined] == list(
            range(1, len(combined) + 1)
        )
        assert replay[-1]["event"] == "run.complete"
        assert (
            await send(client, customer, thread_id, "second", "Yes, refund the duplicate.")
            == run_id
        )
        conflict = await client.post(
            f"/api/threads/{thread_id}/messages",
            json={"text": "different"},
            headers=headers(customer, "second"),
        )
        assert conflict.status_code == 409
        wrong_cursor = await client.get(
            f"/api/runs/{run_id}/events",
            headers={**headers(customer), "Last-Event-ID": first_run + ":1"},
        )
        assert wrong_cursor.status_code == 400
        async with factory() as session:
            refunds = list(
                await session.scalars(
                    select(Refund).where(
                        Refund.sandbox_id == first["sandbox_id"], Refund.charge_id == "ch_alice_2"
                    )
                )
            )
            assert [row.amount_cents for row in refunds] == [24000]
            audits = list(
                await session.scalars(
                    select(AuditLog).where(
                        AuditLog.sandbox_id == first["sandbox_id"],
                        AuditLog.operation == "issue_refund",
                    )
                )
            )
            receipts = list(
                await session.scalars(
                    select(OperationReceipt).where(
                        OperationReceipt.sandbox_id == first["sandbox_id"]
                    )
                )
            )
            assert (
                len(audits) == 1
                and len([r for r in receipts if r.request.get("operation") == "issue_refund"]) == 1
            )
            saved = list(
                await session.scalars(
                    select(RunEvent)
                    .where(RunEvent.sandbox_id == first["sandbox_id"], RunEvent.run_id == run_id)
                    .order_by(RunEvent.sequence)
                )
            )
            assert len(saved) == len(combined)
            messages = list(
                await session.scalars(
                    select(Message).where(Message.sandbox_id == first["sandbox_id"])
                )
            )
            assert len(messages) == 4 and all(not row.input_attachments for row in messages)
        history = await client.get(f"/api/threads/{thread_id}/messages", headers=headers(customer))
        assert "PRIVATE_ATTACHMENT_MARKER" not in history.text + json.dumps(combined)
        assert settings.api_signing_key.get_secret_value() not in json.dumps(combined)
        assert (await client.get("/readyz")).json() == {"status": "ready"}
        assert (await client.get("/docs")).status_code == 200
        schema = (await client.get("/openapi.json")).json()
        assert "HTTPBearer" in schema["components"]["securitySchemes"]
        assert "/api/runs/{run_id}/events" in schema["paths"]


async def test_auth_validation_current_roles_and_same_sandbox_ownership(tmp_path):
    """Check customer boundaries inside a sandbox as well as role changes and expiry."""
    async with gateway(tmp_path) as (client, state, factory, settings):
        data = await demo(client)
        customer = data["tokens"]["customer"]
        thread_id = await thread(client, customer)
        async with factory() as session:
            sandbox = await session.get(Sandbox, data["sandbox_id"])
            bob = await session.get(User, (data["sandbox_id"], "usr_bob"))
            admin = await session.get(User, (data["sandbox_id"], "usr_admin"))
            bob_token, admin_token = (
                Tokens(settings).issue(bob, sandbox),
                Tokens(settings).issue(admin, sandbox),
            )
        assert (
            await client.get(f"/api/threads/{thread_id}", headers=headers(bob_token))
        ).status_code == 404
        actor = Tokens(settings).decode(bob_token)
        with pytest.raises(DomainError):
            await ThreadStore(factory, scope=actor.customer_scope()).owned(thread_id, "cus_alice")
        assert (await client.get("/api/admin/metrics", headers=headers(admin_token))).json() == {
            "runs": {}
        }
        for request_headers in ({}, {"Authorization": "Bearer invalid"}):
            response = await client.get("/api/threads", headers=request_headers)
            assert response.status_code == 401 and response.headers["WWW-Authenticate"] == "Bearer"
        for route, body in (
            ("/api/threads", {"customer_id": "cus_bob"}),
            (
                f"/api/threads/{thread_id}/messages",
                {"text": "PRIVATE_INVALID_INPUT", "sandbox_id": "sbx_other"},
            ),
        ):
            response = await client.post(route, json=body, headers=headers(customer, "invalid"))
            assert response.status_code == 422 and "PRIVATE_INVALID_INPUT" not in response.text
            assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
        assert (
            await client.post("/api/threads", json={}, headers=headers(customer))
        ).status_code == 422
        assert (await client.post("/api/sandboxes", content="a" * 140000)).status_code == 413
        assert (await client.get("/absent")).status_code == 404
        assert (await client.put("/api/threads", headers=headers(customer))).status_code == 405
        assert (
            await client.get("/healthz", headers={"Host": "foreign.invalid"})
        ).status_code == 400
        assert (
            await client.options(
                "/api/threads",
                headers={
                    "Origin": "https://foreign.invalid",
                    "Access-Control-Request-Method": "POST",
                },
            )
        ).json()["error"]["code"] == "cors_rejected"
        async with factory.begin() as session:
            user = await session.get(User, (data["sandbox_id"], "usr_approver"))
            user.role = "supervisor"
        assert (
            await client.get("/api/approvals", headers=headers(data["tokens"]["approver"]))
        ).status_code == 401
        async with factory.begin() as session:
            sandbox = await session.get(Sandbox, data["sandbox_id"])
            sandbox.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        assert (await client.get("/api/threads", headers=headers(customer))).status_code == 401


async def test_real_redis_atomic_buckets_and_http_limits(tmp_path):
    """Race one shared token budget, then verify HTTP 429 and fail-closed dependency behavior."""
    async with gateway(tmp_path, api_user_burst=1, api_user_per_minute=1) as (
        client,
        state,
        factory,
        settings,
    ):
        data = await demo(client)
        token = data["tokens"]["customer"]
        response = await client.get("/api/auth/me", headers=headers(token))
        assert response.status_code == 200
        response = await client.get("/api/auth/me", headers=headers(token))
        assert response.status_code == 429 and 1 <= int(response.headers["Retry-After"]) <= 60
        bucket = Bucket("concurrent", 1, 3)
        results = await asyncio.gather(
            *(state.limiter.check(bucket) for _ in range(12)), return_exceptions=True
        )
        assert sum(result is None for result in results) == 3
        assert all(
            isinstance(result, APIError) and result.status == 429
            for result in results
            if result is not None
        )
        await state.limiter.check(Bucket("other", 1, 1))
        with pytest.raises(APIError):
            await state.limiter.check(Bucket("other", 1, 1), Bucket("unconsumed", 1, 1))
        await state.limiter.check(Bucket("unconsumed", 1, 1))
    async with gateway(tmp_path, api_ip_burst=1, api_ip_per_minute=1) as (
        client,
        state,
        factory,
        settings,
    ):
        assert (await client.get("/api/public/summary")).status_code == 200
        response = await client.get("/api/public/summary", headers={"X-Forwarded-For": "192.0.2.2"})
        assert response.status_code == 429


async def test_intake_event_failure_rolls_back_every_row(tmp_path, monkeypatch):
    """A failed event insert cannot leave accepted input without replay or a run."""
    async with gateway(tmp_path) as (client, state, factory, settings):
        data = await demo(client)
        token = data["tokens"]["customer"]
        thread_id = await thread(client, token)

        async def fail(*args, **kwargs):
            raise RuntimeError("PRIVATE_ERROR_DETAILS")

        monkeypatch.setattr("relay.api.service.append_event", fail)
        response = await client.post(
            f"/api/threads/{thread_id}/messages",
            headers=headers(token, "failed"),
            json={"text": "hello"},
        )
        assert response.status_code == 500 and "PRIVATE_ERROR_DETAILS" not in response.text
        async with factory() as session:
            for model in (Message, Run, RunEvent):
                assert (
                    await session.scalar(
                        select(func.count())
                        .select_from(model)
                        .where(model.sandbox_id == data["sandbox_id"])
                    )
                    == 0
                )


async def test_confirmation_event_failure_rolls_back_decision_and_job(tmp_path, monkeypatch):
    """A stream failure must roll back the human decision and durable wake-up together."""
    async with gateway(tmp_path) as (client, state, factory, settings):
        data = await demo(client)
        token = data["tokens"]["customer"]
        thread_id = await thread(client, token)
        run_id = await send(client, token, thread_id, "first", "Duplicate charge")
        await wait_status(client, token, run_id, "complete")
        run_id = await send(client, token, thread_id, "second", "Please refund")
        waiting = await wait_status(client, token, run_id, "awaiting_confirmation")
        request_id = waiting["waiting_id"]

        async def fail(*args, **kwargs):
            raise RuntimeError("synthetic event failure")

        with monkeypatch.context() as patch:
            patch.setattr("relay.api.service.append_event", fail)
            response = await client.post(
                f"/api/confirmations/{request_id}", json={"accepted": True}, headers=headers(token)
            )
            assert response.status_code == 500
        async with factory() as session:
            request = await session.get(ConfirmationRequest, (data["sandbox_id"], request_id))
            assert request.status == "pending" and request.decided_by is None
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(ResumeJob)
                    .where(ResumeJob.sandbox_id == data["sandbox_id"])
                )
                == 0
            )
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(AuditLog)
                    .where(
                        AuditLog.sandbox_id == data["sandbox_id"],
                        AuditLog.operation == "confirmation.confirmed",
                    )
                )
                == 0
            )
        response = await client.post(
            f"/api/confirmations/{request_id}", json={"accepted": False}, headers=headers(token)
        )
        assert response.status_code == 202
        await wait_status(client, token, run_id, "complete")
        response = await client.post(
            f"/api/confirmations/{request_id}", json={"accepted": True}, headers=headers(token)
        )
        assert response.status_code == 409
        async with factory() as session:
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(Refund)
                    .where(
                        Refund.sandbox_id == data["sandbox_id"], Refund.customer_id == "cus_alice"
                    )
                )
                == 0
            )


async def test_resume_after_checkpoint_and_concurrent_runtime_instances(tmp_path, monkeypatch):
    """Lose publication after a saved graph result, then race two runtime instances on recovery."""
    async with gateway(tmp_path) as (client, state, factory, settings):
        data = await demo(client)
        token = data["tokens"]["customer"]
        thread_id = await thread(client, token)
        original_finish = state.runtime._finish

        async def fail(*args, **kwargs):
            raise RuntimeError("synthetic loss after checkpoint")

        monkeypatch.setattr(state.runtime, "_finish", fail)
        run_id = await send(
            client, token, thread_id, "recover", "Duplicate charge", ["PRIVATE_RECOVERY_INPUT"]
        )
        await wait_status(client, token, run_id, "failed")
        response = await client.post(
            f"/api/threads/{thread_id}/messages",
            headers=headers(token, "blocked"),
            json={"text": "new input"},
        )
        assert response.status_code == 409
        monkeypatch.setattr(state.runtime, "_finish", original_finish)
        second_runtime = Runtime(state.service.settings, factory)
        try:
            second_runtime.schedule(data["sandbox_id"], run_id)
            response = await client.post(
                f"/api/runs/{run_id}/resume", headers=headers(token), json={}
            )
            assert response.status_code == 202
            assert response.json()["status"] != "failed"
            await wait_status(client, token, run_id, "complete")
            async with asyncio.timeout(5):
                while state.runtime.tasks or second_runtime.tasks:
                    await asyncio.sleep(0.02)
        finally:
            await second_runtime.close()
        async with factory() as session:
            messages = list(
                await session.scalars(
                    select(Message).where(Message.sandbox_id == data["sandbox_id"])
                )
            )
            assert len(messages) == 2 and all(not row.input_attachments for row in messages)
            events = list(
                await session.scalars(
                    select(RunEvent)
                    .where(RunEvent.sandbox_id == data["sandbox_id"])
                    .order_by(RunEvent.sequence)
                )
            )
            assert sum(row.kind == "run.complete" for row in events) == 1
            assert [row.sequence for row in events] == list(range(1, len(events) + 1))
        # This next turn reaches structured consent only if the previous input was not appended twice.
        run_id = await send(client, token, thread_id, "next", "Please refund")
        await wait_status(client, token, run_id, "awaiting_confirmation")


async def test_rate_dependency_failure_is_503_and_cors_visible(tmp_path, monkeypatch):
    """A broken admission store fails closed without exposing its connection details."""
    from redis.exceptions import ConnectionError

    async with gateway(tmp_path) as (client, state, factory, settings):

        async def unavailable(*args, **kwargs):
            raise ConnectionError("PRIVATE_REDIS_CONNECTION")

        with monkeypatch.context() as patch:
            patch.setattr(state.limiter.redis, "eval", unavailable)
            response = await client.post(
                "/api/sandboxes", json={}, headers={"Origin": "http://localhost:5173"}
            )
            assert response.status_code == 503 and response.headers["Retry-After"] == "1"
            assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
            assert "PRIVATE_REDIS_CONNECTION" not in response.text
            assert (await client.get("/healthz")).status_code == 200


@pytest.mark.parametrize("setting", ["api_message_burst", "api_sandbox_burst"])
async def test_narrow_route_limits(tmp_path, setting):
    """Model intake and anonymous provisioning have separate, stricter budgets."""
    # Keep the bucket empty across slower CI HTTP round trips, without changing the assertion.
    limits = {setting: 1, setting.replace("burst", "per_minute"): 1}
    async with gateway(tmp_path, **limits) as (client, state, factory, settings):
        data = await demo(client)
        if setting == "api_sandbox_burst":
            response = await client.post("/api/sandboxes", json={})
        else:
            token = data["tokens"]["customer"]
            thread_id = await thread(client, token)
            await send(client, token, thread_id, "first", "Duplicate charge")
            response = await client.post(
                f"/api/threads/{thread_id}/messages",
                headers=headers(token, "retry"),
                json={"text": "second"},
            )
        assert response.status_code == 429 and int(response.headers["Retry-After"]) > 0
