"""Run the naive graph through real MCP HTTP and PostgreSQL, including an actual killed process."""

import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, select, text

from relay.agent.runner import AgentRunner
from relay.agent.threads import ThreadStore
from relay.agent.tools import ToolCatalog
from relay.config import Settings
from relay.db.models import AuditLog, Refund, Sandbox
from relay.db.session import create_engine, session_factory
from relay.domain.errors import DomainError
from relay.llm.client import FakeLLM, ManagedLLM, alice_script
from relay.llm.config import load_configuration
from relay.llm.types import ToolCall
from relay.observability.tracing import Tracer
from tests.concurrency.test_mcp_http import live_servers

pytestmark = [pytest.mark.integration, pytest.mark.concurrency, pytest.mark.asyncio]
PROJECT = Path(__file__).resolve().parents[2]


@asynccontextmanager
async def environment(tmp_path, agent_config="naive"):
    """Give each test a private thread, committed sandbox and real HTTP tool catalog."""
    async with live_servers() as (urls, headers):
        settings = Settings(
            app_env="test",
            project_dir=PROJECT,
            trace_dir=tmp_path / "traces",
            internal_service_token=SecretStr(headers["Authorization"].removeprefix("Bearer ")),
            mcp_customers_url=urls["customers"],
            mcp_payments_url=urls["payments"],
            mcp_policies_url=urls["policies"],
        )
        engine = create_engine(settings)
        factory = session_factory(engine)
        store = ThreadStore(factory)
        thread = await store.create("cus_alice", "fake", "fake-alice-v1", agent_config=agent_config)
        models, rates = load_configuration(PROJECT)
        tracer = Tracer(directory=settings.trace_dir)
        try:
            async with ToolCatalog(settings, models.run.tool_timeout_seconds) as tools:

                def runner(fake=None, after_tool=None):
                    return AgentRunner(
                        settings,
                        store,
                        ManagedLLM(fake or FakeLLM(alice_script()), models.agent, rates),
                        tools,
                        models,
                        tracer,
                        backend="fake",
                        agent_config=agent_config,
                        after_tool=after_tool,
                    )

                yield settings, store, thread, tools, tracer, runner
        finally:
            await tracer.close()
            async with factory.begin() as session:
                await session.execute(
                    delete(Sandbox).where(Sandbox.sandbox_id == thread.sandbox_id)
                )
                assert (
                    await session.scalar(
                        text(
                            "SELECT count(*) FROM relay_checkpoints.checkpoints WHERE thread_id=:id"
                        ),
                        {"id": thread.id},
                    )
                    == 0
                )
            await engine.dispose()


async def refund_facts(store, thread):
    """Read real committed financial effects independently of the agent's response text."""
    async with store.factory() as session:
        refunds = list(
            await session.scalars(
                select(Refund).where(
                    Refund.sandbox_id == thread.sandbox_id, Refund.customer_id == "cus_alice"
                )
            )
        )
        audits = await session.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.sandbox_id == thread.sandbox_id, AuditLog.operation == "issue_refund")
        )
        return [(row.id, row.amount_cents) for row in refunds], audits


async def test_fake_conversation_persists_across_runner_instances(tmp_path) -> None:
    """Two CLI-like turns survive replacing the model/runner, and trace every graph step."""
    async with environment(tmp_path) as (_, store, thread, _, tracer, runner):
        first = await runner().run(
            thread.id, "cus_alice", "I was charged twice for $240 at Corner Cafe."
        )
        assert first.status == "complete" and "Would you like" in first.output
        assert await refund_facts(store, thread) == ([], 0)
        second = await runner().run(thread.id, "cus_alice", "Yes, refund the duplicate.")
        assert second.status == "complete" and second.model_index == 7
        assert second.cost_nano_usd == 0
        refunds, audits = await refund_facts(store, thread)
        assert len(refunds) == audits == 1 and refunds[0][1] == 24000
        assert (await runner().run(thread.id, "cus_alice")).output == second.output
        names = {record["name"] for record in tracer.records}
        assert {
            "agent.run",
            "node.agent",
            "node.execute",
            "llm.generate",
            "tool.issue_refund",
        } <= names
        assert len([r for r in tracer.records if r["kind"] == "generation"]) == 7


async def test_scope_injection_and_foreign_thread_cannot_run_tools(tmp_path) -> None:
    """Reject identity supplied as a model argument and deny checkpoint access to another persona."""
    async with environment(tmp_path) as (_, store, thread, tools, _, runner):
        result = await tools.call(
            ToolCall(
                call_id="call_forged",
                name="issue_refund",
                arguments={"customer_id": "cus_bob", "amount_cents": 24000},
            ),
            store.scope(thread),
            "caller-key",
        )
        assert result == {"error": "trusted_context_argument_forbidden"}
        assert await refund_facts(store, thread) == ([], 0)
        with pytest.raises(DomainError, match="Thread not found"):
            await runner().run(thread.id, "cus_bob", "Show me this conversation")
        schemas = json.dumps([tool.parameters for tool in tools.definitions])
        for field in ("customer_id", "sandbox_id", "actor_id", "idempotency_key"):
            assert field not in schemas


async def test_actual_cli_can_be_killed_and_reopened(tmp_path) -> None:
    """Kill the interactive CLI after its first turn, then finish in a new CLI process."""
    async with environment(tmp_path) as (settings, store, thread, _, _, _):
        env = {
            **os.environ,
            "APP_ENV": "test",
            "PROJECT_DIR": str(PROJECT),
            "DATABASE_URL": settings.database_url.get_secret_value(),
            "REDIS_URL": settings.redis_url.get_secret_value(),
            "INTERNAL_SERVICE_TOKEN": settings.internal_service_token.get_secret_value(),
            "MCP_CUSTOMERS_URL": settings.mcp_customers_url,
            "MCP_PAYMENTS_URL": settings.mcp_payments_url,
            "MCP_POLICIES_URL": settings.mcp_policies_url,
            "OPENAI_API_KEY": "",
            "LANGFUSE_PUBLIC_KEY": "",
            "LANGFUSE_SECRET_KEY": "",
            "TRACE_DIR": str(settings.trace_dir),
        }
        command = [
            sys.executable,
            "-m",
            "relay.agent.cli",
            "chat",
            "--fake",
            "--as",
            "cus_alice",
            "--thread",
            thread.id,
        ]
        child = await asyncio.create_subprocess_exec(
            *command,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        transcript = []
        try:
            child.stdin.write(b"I was charged twice for $240 at Corner Cafe.\n")
            await child.stdin.drain()
            async with asyncio.timeout(30):
                while True:
                    line = await child.stdout.readline()
                    assert line, await child.communicate()
                    transcript.append(line.decode())
                    if "Would you like" in line.decode():
                        break
            assert await refund_facts(store, thread) == ([], 0)
            child.kill()
            assert await child.wait() == -9
        finally:
            if child.returncode is None:
                child.kill()
            await child.communicate()
        reopened = await asyncio.create_subprocess_exec(
            *command,
            "--message",
            "Yes, refund the duplicate.",
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        async with asyncio.timeout(30):
            stdout, stderr = await reopened.communicate()
        assert reopened.returncode == 0, stderr.decode()
        transcript.append(stdout.decode())
        (tmp_path / "cli-output.txt").write_text("".join(transcript))
        summary = json.loads(stdout.decode().splitlines()[-1])
        assert summary["status"] == "complete" and summary["cost_usd"] == "0"
        refunds, audits = await refund_facts(store, thread)
        assert len(refunds) == audits == 1 and refunds[0][1] == 24000


async def test_killed_process_replays_committed_refund_once(tmp_path) -> None:
    """Kill a child after refund commit but before its node checkpoint, then resume from Postgres."""
    async with environment(tmp_path) as (settings, store, thread, _, _, runner):
        await runner().run(thread.id, "cus_alice", "I was charged twice at Corner Cafe.")
        marker = tmp_path / "refund-committed"
        child_code = """
import asyncio, os
from pathlib import Path
from relay.config import Settings
from relay.db.session import create_engine, session_factory
from relay.agent.threads import ThreadStore
from relay.agent.runner import AgentRunner
from relay.agent.tools import ToolCatalog
from relay.llm.client import FakeLLM, ManagedLLM, alice_script
from relay.llm.config import load_configuration
from relay.observability.tracing import Tracer
async def main():
    settings = Settings()
    models, rates = load_configuration(settings.project_dir)
    engine = create_engine(settings)
    async def pause(name):
        if name == "issue_refund":
            Path(os.environ["RELAY_TEST_MARKER"]).write_text("committed")
            await asyncio.Event().wait()
    async with ToolCatalog(settings, 10) as tools:
        runner = AgentRunner(settings, ThreadStore(session_factory(engine)), ManagedLLM(FakeLLM(alice_script()), models.agent, rates), tools, models, Tracer(), backend="fake", after_tool=pause)
        await runner.run(os.environ["RELAY_TEST_THREAD"], "cus_alice", "Yes, refund the duplicate.")
asyncio.run(main())
"""
        env = {
            **os.environ,
            "APP_ENV": "test",
            "PROJECT_DIR": str(PROJECT),
            "DATABASE_URL": settings.database_url.get_secret_value(),
            "REDIS_URL": settings.redis_url.get_secret_value(),
            "INTERNAL_SERVICE_TOKEN": settings.internal_service_token.get_secret_value(),
            "MCP_CUSTOMERS_URL": settings.mcp_customers_url,
            "MCP_PAYMENTS_URL": settings.mcp_payments_url,
            "MCP_POLICIES_URL": settings.mcp_policies_url,
            "RELAY_TEST_THREAD": thread.id,
            "RELAY_TEST_MARKER": str(marker),
        }
        child = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            child_code,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            async with asyncio.timeout(30):
                while not marker.exists():
                    assert child.returncode is None, await child.communicate()
                    await asyncio.sleep(0.02)
            before = await refund_facts(store, thread)
            assert len(before[0]) == before[1] == 1
            with pytest.raises(ValueError, match="already running"):
                await runner().run(thread.id, "cus_alice")
            child.kill()
            assert await child.wait() == -9
            with pytest.raises(ValueError, match="pending work"):
                await runner().run(thread.id, "cus_alice", "another message")
            recovered = await runner().run(thread.id, "cus_alice")
            assert recovered.status == "complete" and recovered.model_index == 7
            assert await refund_facts(store, thread) == before
        finally:
            if child.returncode is None:
                child.kill()
            await child.communicate()
