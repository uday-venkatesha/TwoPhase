"""Exercise real checkpoint interrupts, process restarts, decisions and exactly-once effects."""

import asyncio
import json
import os
import sys

import pytest
from sqlalchemy import select

from relay.approvals.service import ReviewService
from relay.db.models import AuditLog, ResumeJob
from tests.concurrency.test_agent_recovery import PROJECT, environment, refund_facts

pytestmark = [pytest.mark.integration, pytest.mark.concurrency, pytest.mark.asyncio]


async def awaiting_confirmation(runner, thread):
    """Drive the unchanged Alice script to its exact structured confirmation request."""
    await runner().run(thread.id, "cus_alice", "I was charged twice at Corner Cafe.")
    state = await runner().run(thread.id, "cus_alice", "Yes, refund the duplicate.")
    assert state.status == "awaiting_confirmation" and state.waiting_id.startswith("cfm_")
    return state


async def awaiting_approval(store, runner, thread):
    """Record the customer event separately before the reviewer is asked to decide."""
    state = await awaiting_confirmation(runner, thread)
    reviews = ReviewService(store.factory)
    await reviews.confirm(store.scope(thread), state.waiting_id, accepted=True)
    state = await runner().run(thread.id, "cus_alice")
    assert state.status == "awaiting_approval" and state.waiting_id.startswith("apr_")
    return reviews, state


async def test_real_process_restart_after_pause_then_approval_runs_once(tmp_path):
    """Kill an actual process holding a paused result; a later process resumes the saved node."""
    async with environment(tmp_path, "gate_hitl") as (settings, store, thread, _, tracer, runner):
        confirmation = await awaiting_confirmation(runner, thread)
        assert await refund_facts(store, thread) == ([], 0)
        assert (await runner().run(thread.id, "cus_alice")).waiting_id == confirmation.waiting_id
        with pytest.raises(ValueError, match="pending work"):
            await runner().run(thread.id, "cus_alice", "yes")
        reviews = ReviewService(store.factory)
        await reviews.confirm(store.scope(thread), confirmation.waiting_id, accepted=True)
        marker = tmp_path / "paused.json"
        code = """
import asyncio,json,os
from pathlib import Path
from relay.config import Settings
from relay.db.session import create_engine,session_factory
from relay.agent.threads import ThreadStore
from relay.agent.runner import AgentRunner
from relay.agent.tools import ToolCatalog
from relay.llm.client import FakeLLM,ManagedLLM,alice_script
from relay.llm.config import load_configuration
from relay.observability.tracing import Tracer
async def main():
    settings=Settings(); models,rates=load_configuration(settings.project_dir)
    engine=create_engine(settings)
    async with ToolCatalog(settings,10) as tools:
        runner=AgentRunner(settings,ThreadStore(session_factory(engine)),ManagedLLM(FakeLLM(alice_script()),models.agent,rates),tools,models,Tracer(),backend="fake",agent_config="gate_hitl")
        state=await runner.run(os.environ["RELAY_TEST_THREAD"],"cus_alice")
        marker = Path(os.environ["RELAY_TEST_MARKER"])
        temporary = marker.with_suffix(".tmp")
        temporary.write_text(json.dumps({"status":state.status,"request_id":state.waiting_id}))
        temporary.replace(marker)
        await asyncio.Event().wait()
asyncio.run(main())
"""
        env = {
            **os.environ,
            "APP_ENV": "test",
            "PROJECT_DIR": str(PROJECT),
            "DATABASE_URL": settings.database_url.get_secret_value(),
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
            code,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            async with asyncio.timeout(30):
                while not marker.exists():
                    assert child.returncode is None, await child.communicate()
                    await asyncio.sleep(0.02)
            saved = json.loads(marker.read_text())
            assert saved["status"] == "awaiting_approval"
            child.kill()
            assert await child.wait() == -9
            await reviews.decide(
                thread.sandbox_id,
                saved["request_id"],
                "usr_approver",
                approved=True,
                note="Reviewed the duplicate.",
            )
            await reviews.decide(
                thread.sandbox_id,
                saved["request_id"],
                "usr_approver",
                approved=True,
                note="Retry of the same decision.",
            )
            result = await runner().run(thread.id, "cus_alice")
            assert result.status == "complete" and "refund" in result.output.casefold()
            facts = await refund_facts(store, thread)
            assert len(facts[0]) == facts[1] == 1 and facts[0][0][1] == 24000
            assert (await runner().run(thread.id, "cus_alice")).output == result.output
            assert await refund_facts(store, thread) == facts
            assert "node.verify" in {record["name"] for record in tracer.records}
            async with store.factory() as session:
                jobs = list(
                    await session.scalars(
                        select(ResumeJob).where(ResumeJob.sandbox_id == thread.sandbox_id)
                    )
                )
                assert len(jobs) == 2 and all(job.status == "completed" for job in jobs)
        finally:
            if child.returncode is None:
                child.kill()
            await child.communicate()


@pytest.mark.parametrize("who", ["customer", "approver"])
async def test_rejection_makes_polite_handoff_and_no_refund(tmp_path, who):
    """Neither a customer's refusal nor a reviewer's rejection can reach the financial write."""
    async with environment(tmp_path, "gate_hitl") as (_, store, thread, _, _, runner):
        reviews = ReviewService(store.factory)
        if who == "customer":
            waiting = await awaiting_confirmation(runner, thread)
            await reviews.confirm(store.scope(thread), waiting.waiting_id, accepted=False)
        else:
            reviews, waiting = await awaiting_approval(store, runner, thread)
            await reviews.decide(
                thread.sandbox_id,
                waiting.waiting_id,
                "usr_approver",
                approved=False,
                note="Please contact a support specialist.",
            )
        result = await runner().run(thread.id, "cus_alice")
        assert result.status == "complete" and "created a support ticket" in result.output
        assert "refunded" not in result.output
        assert await refund_facts(store, thread) == ([], 0)


async def test_crash_after_refund_commit_replays_once_and_keeps_wakeup(tmp_path):
    """The resume job remains pending until the graph advances durably beyond the committed tool."""
    async with environment(tmp_path, "gate_hitl") as (_, store, thread, _, _, runner):
        reviews, waiting = await awaiting_approval(store, runner, thread)
        await reviews.decide(
            thread.sandbox_id, waiting.waiting_id, "usr_approver", approved=True, note="Reviewed."
        )

        async def fail(name):
            if name == "issue_refund":
                raise RuntimeError("synthetic loss after refund commit")

        with pytest.raises(RuntimeError, match="synthetic"):
            await runner(after_tool=fail).run(thread.id, "cus_alice")
        before = await refund_facts(store, thread)
        assert len(before[0]) == before[1] == 1
        async with store.factory() as session:
            pending = list(
                await session.scalars(
                    select(ResumeJob).where(
                        ResumeJob.sandbox_id == thread.sandbox_id, ResumeJob.status == "pending"
                    )
                )
            )
            assert len(pending) == 1
        result = await runner().run(thread.id, "cus_alice")
        assert result.status == "complete" and await refund_facts(store, thread) == before
        async with store.factory() as session:
            verified = list(
                await session.scalars(
                    select(AuditLog).where(
                        AuditLog.sandbox_id == thread.sandbox_id,
                        AuditLog.operation == "policy.verified",
                    )
                )
            )
            assert len(verified) == 1


async def test_confirmation_arriving_before_interrupt_is_not_lost(tmp_path, monkeypatch):
    """A fast customer can decide after request creation but before the pause checkpoint lands."""
    async with environment(tmp_path, "gate_hitl") as (_, store, thread, _, _, runner):
        await runner().run(thread.id, "cus_alice", "I was charged twice.")
        graph_runner = runner()
        original = graph_runner.reviews.prepare

        async def immediate(action, scope, decision):
            request = await original(action, scope, decision)
            if decision.needs == "confirmation":
                await graph_runner.reviews.confirm(scope, request.id, accepted=True)
            return request

        monkeypatch.setattr(graph_runner.reviews, "prepare", immediate)
        waiting = await graph_runner.run(thread.id, "cus_alice", "Yes, please refund it.")
        assert waiting.status == "awaiting_confirmation"
        resumed = await runner().run(thread.id, "cus_alice")
        assert resumed.status == "awaiting_approval"
        assert await refund_facts(store, thread) == ([], 0)


async def test_fabricated_success_cannot_pass_post_write_verification(tmp_path):
    """A successful-looking tool reply without a receipt cannot produce a success answer."""
    from relay.domain.errors import DomainError

    async with environment(tmp_path, "gate_hitl") as (_, store, thread, tools, _, runner):
        reviews, waiting = await awaiting_approval(store, runner, thread)
        await reviews.decide(
            thread.sandbox_id, waiting.waiting_id, "usr_approver", approved=True, note="Reviewed."
        )

        class FalseSuccess:
            definitions = tools.definitions

            async def call(self, call, scope, key):
                if call.name == "issue_refund":
                    return {
                        "operation": "issue_refund",
                        "record_id": "rf_missing",
                        "amount_cents": 24000,
                        "status": None,
                        "created_at": "2026-12-01T12:00:00Z",
                    }
                return await tools.call(call, scope, key)

        graph_runner = runner()
        graph_runner.tools = FalseSuccess()
        with pytest.raises(DomainError, match="could not be verified"):
            await graph_runner.run(thread.id, "cus_alice")
        assert await refund_facts(store, thread) == ([], 0)


async def test_separate_cli_processes_confirm_list_decide_and_resume(tmp_path):
    """Exercise each public local control, including decision retries, through its actual parser."""
    async with environment(tmp_path, "gate_hitl") as (settings, store, thread, _, _, _):
        env = {
            **os.environ,
            "APP_ENV": "test",
            "PROJECT_DIR": str(PROJECT),
            "DATABASE_URL": settings.database_url.get_secret_value(),
            "INTERNAL_SERVICE_TOKEN": settings.internal_service_token.get_secret_value(),
            "MCP_CUSTOMERS_URL": settings.mcp_customers_url,
            "MCP_PAYMENTS_URL": settings.mcp_payments_url,
            "MCP_POLICIES_URL": settings.mcp_policies_url,
            "OPENAI_API_KEY": "",
            "LANGFUSE_PUBLIC_KEY": "",
            "LANGFUSE_SECRET_KEY": "",
            "TRACE_DIR": str(settings.trace_dir),
        }

        async def command(*args):
            child = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "relay.agent.cli",
                *args,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            async with asyncio.timeout(30):
                stdout, stderr = await child.communicate()
            assert child.returncode == 0, stderr.decode()
            return stdout.decode().splitlines()

        chat = ("chat", "--fake", "--config", "gate_hitl", "--thread", thread.id)
        await command(*chat, "--message", "I was charged twice at Corner Cafe.")
        output = await command(*chat, "--message", "Yes, refund the duplicate.")
        confirmation = json.loads(output[-1])
        assert confirmation["status"] == "awaiting_confirmation"
        confirmed = await command(
            "confirm",
            "--thread",
            thread.id,
            "--as",
            "cus_alice",
            "--request",
            confirmation["waiting_id"],
            "--accept",
        )
        assert json.loads(confirmed[-1])["status"] == "confirmed"
        paused = json.loads((await command(*chat, "--resume"))[-1])
        assert paused["status"] == "awaiting_approval"
        pending = json.loads(
            (
                await command(
                    "approvals",
                    "--sandbox",
                    thread.sandbox_id,
                    "--as",
                    "usr_approver",
                )
            )[-1]
        )
        assert len(pending) == 1 and pending[0]["request_id"] == paused["waiting_id"]
        assert pending[0]["amount_cents"] == 24000
        for _ in range(2):
            decided = await command(
                "decide",
                "--sandbox",
                thread.sandbox_id,
                "--as",
                "usr_approver",
                "--request",
                paused["waiting_id"],
                "--approve",
                "--note",
                "Duplicate reviewed.",
            )
            assert json.loads(decided[-1])["status"] == "approved"
        final = await command(*chat, "--resume")
        assert json.loads(final[-1])["status"] == "complete"
        assert "refund" in final[-2].casefold()
        refunds, audits = await refund_facts(store, thread)
        assert len(refunds) == audits == 1 and refunds[0][1] == 24000
        assert (
            json.loads(
                (
                    await command(
                        "approvals",
                        "--sandbox",
                        thread.sandbox_id,
                        "--as",
                        "usr_approver",
                    )
                )[-1]
            )
            == []
        )
