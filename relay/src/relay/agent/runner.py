"""Authorize a thread before checkpoint access, serialize its runs and resume pending steps."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url
from structlog.contextvars import bound_contextvars

from relay.agent.graph import Tools, build_graph
from relay.agent.reader import Document, QuarantinedReader
from relay.agent.state import AgentState
from relay.agent.threads import ThreadStore
from relay.approvals.service import ReviewService
from relay.config import Settings
from relay.llm.client import FakeLLM, ManagedLLM
from relay.llm.config import Models
from relay.llm.types import ModelError
from relay.observability.tracing import Tracer
from relay.policy.loader import load_policies
from relay.policy.store import GateStore


class AgentRunner:
    """Run the naive comparison or gated graph only in local development or tests."""

    def __init__(
        self,
        settings: Settings,
        store: ThreadStore,
        llm: ManagedLLM,
        tools: Tools,
        models: Models,
        tracer: Tracer,
        *,
        backend: str,
        agent_config: Literal["naive", "gate", "gate_hitl", "full"] = "naive",
        after_tool: Callable[[str], Awaitable[None]] | None = None,
        reader_llm: ManagedLLM | None = None,
        reader_tracer: Tracer | None = None,
    ) -> None:
        """Keep test fault injection outside user-visible CLI arguments."""
        if settings.app_env == "production":
            raise ValueError("The naive baseline is disabled in production")
        self.settings, self.store, self.llm, self.tools = settings, store, llm, tools
        self.agent_config = agent_config
        self.gate = (
            GateStore(store.factory, load_policies(settings.project_dir / "policies"))
            if agent_config != "naive"
            else None
        )
        self.reviews = (
            ReviewService(store.factory) if agent_config in ("gate_hitl", "full") else None
        )
        if agent_config == "full" and reader_llm is None:
            raise ValueError("Full configuration requires an isolated reader model")
        self.reader = (
            QuarantinedReader(store.factory, reader_llm, reader_tracer or tracer)
            if agent_config == "full" and reader_llm is not None
            else None
        )
        self.models, self.tracer, self.backend, self.after_tool = (
            models,
            tracer,
            backend,
            after_tool,
        )
        self.instructions = (settings.project_dir / "config/agent-prompt.txt").read_text()

    async def run(
        self,
        thread_id: str,
        customer_id: str,
        message: str | None = None,
        *,
        attachments: list[str] | None = None,
        new_run_id: str | None = None,
    ) -> AgentState:
        """Resume a pending graph with None, or append a new user turn after the previous run ends."""
        if attachments and (
            message is None
            or len(attachments) > 4
            or any(not value or len(value) > 8000 for value in attachments)
        ):
            raise ValueError(
                "Attachments require a new message, at most four texts of 1–8000 characters"
            )
        if new_run_id is not None and not re.fullmatch(r"run_[a-z0-9_]{1,96}", new_run_id):
            raise ValueError("Invalid caller-assigned run identifier")
        thread = await self.store.owned(thread_id, customer_id)
        if thread.agent_config != self.agent_config:
            raise ValueError("Thread policy configuration differs from the selected configuration")
        model_name = (
            self.llm.backend.script_id
            if isinstance(self.llm.backend, FakeLLM)
            else self.models.agent.model
        )
        if thread.backend != self.backend or thread.model_name != model_name:
            raise ValueError("Thread backend/model differs from the selected configuration")
        scope = self.store.scope(thread)
        dsn = (
            make_url(self.settings.database_url.get_secret_value())
            .set(drivername="postgresql")
            .render_as_string(hide_password=False)
        )
        async with await AsyncConnection.connect(
            dsn,
            autocommit=True,
            prepare_threshold=0,
            row_factory=dict_row,
            connect_timeout=10,
            options="-c search_path=relay_checkpoints,public -c timezone=UTC -c statement_timeout=10000",
        ) as connection:
            row = await (
                await connection.execute(
                    "SELECT pg_try_advisory_lock(hashtextextended(%s,0)) AS acquired", (thread_id,)
                )
            ).fetchone()
            if not row or not row["acquired"]:
                raise ValueError("This thread is already running in another process")
            saver = AsyncPostgresSaver(
                connection,
                serde=JsonPlusSerializer(
                    pickle_fallback=False, allowed_json_modules=[], allowed_msgpack_modules=[]
                ),
            )
            graph = build_graph(
                llm=self.llm,
                tools=self.tools,
                scope=scope,
                limits=self.models.run,
                tracer=self.tracer,
                instructions=self.instructions,
                checkpointer=saver,
                after_tool=self.after_tool,
                gate=self.gate,
                reviews=self.reviews,
                reader=self.reader,
            )
            config: RunnableConfig = {
                "configurable": {"thread_id": thread_id},
                # Each permitted tool now has an extra gate step. Business budgets stay unchanged.
                "recursion_limit": self.models.run.recursion_limit
                + (
                    self.models.run.max_tool_calls
                    * (7 if self.reader is not None else 6 if self.reviews is not None else 1)
                    + (1 if self.reader is not None else 0)
                    if self.gate is not None
                    else 0
                ),
            }
            snapshot = await graph.aget_state(config)
            previous = AgentState.model_validate(snapshot.values) if snapshot.values else None
            if previous is not None and previous.run_id == new_run_id:
                # A retried HTTP intake resumes this exact run, without appending its message twice.
                message = None
            graph_input: AgentState | Command[str] | None
            if previous and (
                previous.thread_id,
                previous.sandbox_id,
                previous.customer_id,
                previous.actor_id,
            ) != (thread.id, scope.sandbox_id, scope.customer_id, scope.actor_id):
                raise ValueError("Checkpoint ownership does not match its thread")
            if snapshot.next:
                if message is not None:
                    raise ValueError(
                        "Thread has pending work; use --resume before adding a message"
                    )
                assert previous is not None
                state, graph_input = previous, None
                if snapshot.interrupts:
                    if self.reviews is None or previous.waiting_id is None:
                        raise ValueError("Interrupt is missing its durable review request")
                    job = await self.reviews.wakeup(
                        scope, thread.id, previous.run_id, previous.waiting_id
                    )
                    if job is None:
                        return previous
                    graph_input = Command(
                        resume={snapshot.interrupts[0].id: {"request_id": job.request_id}}
                    )
            elif message is None:
                if previous is None:
                    raise ValueError("This thread has no saved conversation")
                if self.reviews is not None:
                    await self.reviews.acknowledge(scope, thread.id, None)
                return previous
            else:
                if not message.strip() or len(message) > 2000 or "\x00" in message:
                    raise ValueError("Message must contain 1–2000 characters without null bytes")
                state = AgentState(
                    thread_id=thread.id,
                    **scope.model_dump(),
                    run_id=new_run_id or f"run_{uuid4().hex}",
                    started_at=datetime.now(UTC).isoformat(),
                    model_index=previous.model_index if previous else 0,
                    messages=[
                        *(previous.messages if previous else []),
                        {"role": "user", "content": message},
                    ],
                )
                if attachments:
                    if self.gate is not None:
                        await self.gate.expose(scope, thread.id, state.run_id)
                    if self.reader is not None:
                        state.reader_batch_id = await self.reader.prepare(
                            scope,
                            thread.id,
                            state.run_id,
                            f"{thread.id}:{state.run_id}:attachments",
                            {},
                            [Document(source="attachment", text=text) for text in attachments],
                        )
                        state.reader_attachment = True
                    else:
                        state.messages.extend(
                            {"role": "user", "content": "Untrusted attachment: " + text}
                            for text in attachments
                        )
                graph_input = state
            remaining = self.models.run.timeout_seconds - state.elapsed_ms / 1000
            if remaining <= 0:
                raise ModelError("Saved run exhausted its time budget")
            try:
                with (
                    bound_contextvars(thread_id=thread.id, run_id=state.run_id),
                    self.tracer.run(
                        thread_id=thread.id, run_id=state.run_id, sandbox_id=scope.sandbox_id
                    ),
                ):
                    async with asyncio.timeout(remaining):
                        result = await graph.ainvoke(graph_input, config, durability="sync")
                    parsed = AgentState.model_validate(
                        {key: value for key, value in result.items() if key != "__interrupt__"}
                    )
                    if self.reviews is not None:
                        await self.reviews.acknowledge(scope, thread.id, parsed.waiting_id)
                    return parsed
            finally:
                await self.tracer.flush()
