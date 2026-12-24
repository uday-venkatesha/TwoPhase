"""Run accepted work in this API process, with persisted checkpoints and explicit recovery."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import structlog
from openai import AsyncOpenAI
from psycopg import AsyncConnection
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.agent.runner import AgentRunner
from relay.agent.state import AgentState
from relay.agent.threads import ThreadStore
from relay.agent.tools import ToolCatalog
from relay.api.config import APISettings
from relay.api.repository import TERMINAL, append_event
from relay.db.models import AgentThread, AuditLog, Message, Run, Sandbox, User
from relay.llm.client import (
    Backend,
    FakeLLM,
    ManagedLLM,
    OpenAIBackend,
    RequestLimiter,
    alice_script,
    text_reply,
)
from relay.llm.config import load_configuration, role_rates
from relay.observability.tracing import create_tracer

log = structlog.get_logger(__name__)


class Runtime:
    """Own bounded local tasks; durable worker dispatch belongs to Phase 10."""

    def __init__(self, settings: APISettings, factory: async_sessionmaker[AsyncSession]) -> None:
        """Share provider pacing across runs without sharing conversation state."""
        self.settings, self.factory = settings, factory
        self.models, self.rates = load_configuration(settings.project_dir)
        self.limiter = RequestLimiter(self.models.agent)
        self.slots = asyncio.Semaphore(settings.api_background_concurrency)
        self.tasks: dict[tuple[str, str], asyncio.Task[None]] = {}
        self.requested: set[tuple[str, str]] = set()
        self.closing = False

    def schedule(self, sandbox_id: str, run_id: str) -> None:
        """Coalesce retries, including a decision arriving while the previous task finishes."""
        if self.closing:
            return
        key = (sandbox_id, run_id)
        self.requested.add(key)
        if key not in self.tasks:
            self.tasks[key] = asyncio.create_task(self._drive(key), name="relay-run-" + run_id)

    async def close(self) -> None:
        """Cancel and observe tasks before closing the shared database pool."""
        self.closing = True
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _drive(self, key: tuple[str, str]) -> None:
        try:
            while key in self.requested and not self.closing:
                self.requested.discard(key)
                async with self.slots:
                    await self._execute(*key)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Provider/database exceptions may include private payloads; log only the class.
            log.error("api.run.unavailable", run_id=key[1], error_type=type(exc).__name__)
        finally:
            self.tasks.pop(key, None)
            self.requested.discard(key)

    async def _execute(self, sandbox_id: str, run_id: str) -> None:
        dsn = (
            make_url(self.settings.database_url.get_secret_value())
            .set(drivername="postgresql")
            .render_as_string(hide_password=False)
        )
        # The connection owns this lock and releases it even after process death. It is not a lease.
        async with await AsyncConnection.connect(
            dsn, autocommit=True, connect_timeout=10
        ) as connection:
            async with asyncio.timeout(self.models.run.timeout_seconds + 15):
                while True:
                    cursor = await connection.execute(
                        "SELECT pg_try_advisory_lock(hashtextextended(%s,0))", ("api:" + run_id,)
                    )
                    result = await cursor.fetchone()
                    if result and result[0]:
                        break
                    await asyncio.sleep(0.1)
            try:
                inputs = await self._start(sandbox_id, run_id)
                if inputs is None:
                    return
                thread, message = inputs
                state = await self._run(thread, message, run_id)
                await self._finish(sandbox_id, run_id, state)
            except asyncio.CancelledError:
                await self._failed(sandbox_id, run_id, "interrupted")
                raise
            except Exception as exc:
                log.warning("api.run.failed", run_id=run_id, error_type=type(exc).__name__)
                await self._failed(sandbox_id, run_id, "run_failed")

    async def _start(self, sandbox_id: str, run_id: str) -> tuple[AgentThread, Message] | None:
        async with self.factory.begin() as session:
            run = await self._locked(session, sandbox_id, run_id)
            if run is None or run.status in (
                *TERMINAL,
                "awaiting_confirmation",
                "awaiting_approval",
            ):
                return None
            thread = await session.get(AgentThread, (sandbox_id, run.thread_id))
            sandbox = await session.get(Sandbox, sandbox_id)
            user = await session.get(User, (sandbox_id, thread.actor_id)) if thread else None
            if (
                thread is None
                or thread.agent_config != "full"
                or user is None
                or (user.role, user.customer_id) != ("customer", run.customer_id)
                or sandbox is None
                or sandbox.is_template
                or sandbox.expires_at is None
                or sandbox.expires_at <= datetime.now(UTC)
            ):
                raise ValueError("Run owner is no longer valid")
            message = await session.get(Message, (sandbox_id, run.message_id))
            assert message is not None
            run.status, run.error_code = "running", None
            await append_event(session, run, "run.started", {"status": "running"})
            self._audit(session, run, thread.actor_id, "api.run.started")
            return thread, message

    async def _run(self, thread: AgentThread, message: Message, run_id: str) -> AgentState:
        tracer = create_tracer(self.settings)
        client: AsyncOpenAI | None = None
        try:
            backend: Backend
            reader_backend: Backend
            if thread.backend == "fake":
                backend = FakeLLM(alice_script())
                reader_backend = FakeLLM(
                    [text_reply('{"claims": [], "warnings": []}')] * 10, script_id="fake-reader"
                )
            else:
                if self.settings.openai_api_key is None:
                    raise ValueError("OpenAI credentials are unavailable")
                client = AsyncOpenAI(
                    api_key=self.settings.openai_api_key.get_secret_value(),
                    max_retries=0,
                )
                backend = OpenAIBackend(client, self.models.agent)
                reader_backend = OpenAIBackend(client, self.models.reader)
            async with ToolCatalog(self.settings, self.models.run.tool_timeout_seconds) as tools:
                store = ThreadStore(self.factory, scope=ThreadStore.scope(thread))

                async def progress(tool_name: str) -> None:
                    async with self.factory.begin() as session:
                        run = await self._locked(session, thread.sandbox_id, run_id)
                        assert run is not None
                        await append_event(session, run, "tool.completed", {"tool": tool_name})

                runner = AgentRunner(
                    self.settings,
                    store,
                    ManagedLLM(backend, self.models.agent, self.rates, limiter=self.limiter),
                    tools,
                    self.models,
                    tracer,
                    backend=thread.backend,
                    agent_config="full",
                    after_tool=progress,
                    reader_llm=ManagedLLM(
                        reader_backend,
                        self.models.reader,
                        role_rates(self.settings.project_dir, self.models.reader),
                        limiter=self.limiter,
                    ),
                )
                return await runner.run(
                    thread.id,
                    thread.customer_id,
                    message.content,
                    attachments=message.input_attachments,
                    new_run_id=run_id,
                )
        finally:
            try:
                if client is not None:
                    await client.close()
            finally:
                await tracer.close()

    async def _finish(self, sandbox_id: str, run_id: str, state: AgentState) -> None:
        if state.run_id != run_id:
            raise ValueError("Checkpoint run does not match API intake")
        async with self.factory.begin() as session:
            run = await self._locked(session, sandbox_id, run_id)
            assert run is not None
            run.status, run.output = state.status, state.output
            run.waiting_id, run.waiting_kind = state.waiting_id, state.waiting_kind
            run.input_tokens, run.output_tokens = state.input_tokens, state.output_tokens
            run.cost_nano_usd, run.error_code = state.cost_nano_usd, None
            message = await session.get(Message, (sandbox_id, run.message_id))
            assert message is not None
            # Reader/checkpoint progress is durable before the second private intake copy is cleared.
            message.input_attachments = []
            if state.status in TERMINAL:
                session.add(
                    Message(
                        sandbox_id=sandbox_id,
                        id="msg_" + uuid4().hex,
                        thread_id=run.thread_id,
                        customer_id=run.customer_id,
                        request_key="assistant:" + run_id,
                        role="assistant",
                        content=state.output or "The run has finished.",
                        request_digest="",
                        input_attachments=[],
                    )
                )
            await append_event(
                session,
                run,
                "run." + state.status,
                {
                    "status": state.status,
                    "output": state.output,
                    "waiting_id": state.waiting_id,
                    "waiting_kind": state.waiting_kind,
                },
            )
            self._audit(session, run, state.actor_id, "api.run." + state.status)

    async def _failed(self, sandbox_id: str, run_id: str, code: str) -> None:
        async with self.factory.begin() as session:
            run = await self._locked(session, sandbox_id, run_id)
            if run is None or run.status in TERMINAL:
                return
            run.status, run.error_code = "failed", code
            await append_event(session, run, "run.failed", {"status": "failed", "code": code})
            thread = await session.get(AgentThread, (sandbox_id, run.thread_id))
            assert thread is not None
            self._audit(session, run, thread.actor_id, "api.run.failed")

    @staticmethod
    async def _locked(session: AsyncSession, sandbox_id: str, run_id: str) -> Run | None:
        return await session.scalar(
            select(Run)
            .where(
                Run.sandbox_id == sandbox_id,
                Run.id == run_id,
            )
            .with_for_update()
        )

    @staticmethod
    def _audit(session: AsyncSession, run: Run, actor: str, operation: str) -> None:
        session.add(
            AuditLog(
                sandbox_id=run.sandbox_id,
                id="aud_" + uuid4().hex,
                actor=actor,
                operation=operation,
                details={"run_id": run.id, "thread_id": run.thread_id},
            )
        )
