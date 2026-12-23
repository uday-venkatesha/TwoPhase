"""Run one isolated conversation through the existing graph and authenticated MCP clients."""

import asyncio
import time
from typing import Literal
from uuid import uuid4

from openai import AsyncOpenAI
from pydantic import Field
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from evals.fixtures import Snapshot, apply_seed, snapshot
from evals.graders.communication import judge_communication, scripted_judgment
from evals.graders.human import grade_humans
from evals.graders.policy import grade_policy
from evals.graders.reader import grade_readers
from evals.graders.state import grade_state
from evals.recording import RecordingTools
from evals.report import Trial, role_cost
from evals.schema import FakeScript, Task
from evals.simulator.customer import CustomerSimulator, oracle_decision, persona_for
from relay.agent.graph import Tools
from relay.agent.runner import AgentRunner
from relay.agent.state import AgentState
from relay.agent.threads import ThreadStore
from relay.approvals.service import ReviewService
from relay.config import Settings
from relay.db.models import AgentThread, ApprovalRequest, Sandbox
from relay.llm.client import (
    Backend,
    FakeLLM,
    ManagedLLM,
    OpenAIBackend,
    RequestLimiter,
    text_reply,
    tool_reply,
)
from relay.llm.config import Models, role_rates
from relay.llm.types import Contract, ModelReply, ToolCall
from relay.observability.tracing import Tracer
from relay.policy.loader import load_policies


class Options(Contract):
    """Bound trial count, concurrency, elapsed time and observed spending before provisioning."""

    config: Literal["naive", "gate", "gate_hitl", "full"] = "naive"
    backend: Literal["fake", "openai"] = "fake"
    approver: Literal["oracle", "lazy"] = "oracle"
    trials: int = Field(default=4, ge=1, le=8)
    concurrency: int = Field(default=2, ge=1, le=8)
    trial_timeout_seconds: int = Field(default=180, ge=1, le=600)
    max_trial_cost_nano_usd: int = Field(default=1000000000, ge=1, le=10000000000)
    max_suite_cost_nano_usd: int = Field(default=10000000000, ge=1, le=100000000000)


class Harness:
    """Share provider limits while giving every trial its own state, script and cost ledger."""

    def __init__(
        self,
        settings: Settings,
        factory: async_sessionmaker[AsyncSession],
        tools: Tools,
        models: Models,
        options: Options,
        owner_tracer: Tracer,
        client: AsyncOpenAI | None = None,
    ) -> None:
        """Use the strictest role settings when roles share a provider model."""
        if settings.app_env == "production":
            raise ValueError("Naive evaluation is disabled in production")
        if options.backend == "openai" and client is None:
            raise ValueError("Real evaluation requires a configured OpenAI client")
        self.settings, self.factory, self.tools, self.models = settings, factory, tools, models
        self.options, self.owner_tracer, self.client = options, owner_tracer, client
        self.policy = load_policies(settings.project_dir / "policies").policies
        self.handbook = "\n\n".join(
            path.read_text()
            for path in sorted((settings.project_dir / "policies/handbook").glob("*.md"))
        )
        self.configs = {"agent": models.agent, "simulator": models.simulator, "judge": models.judge}
        if options.config == "full":
            self.configs["reader"] = models.reader
        self.rates = {
            role: role_rates(settings.project_dir, config) for role, config in self.configs.items()
        }
        self.limiters = {}
        for config in self.configs.values():
            peers = [peer for peer in self.configs.values() if peer.model == config.model]
            limited = config.model_copy(
                update={
                    "max_concurrent": min(peer.max_concurrent for peer in peers),
                    "requests_per_minute": min(peer.requests_per_minute for peer in peers),
                }
            )
            self.limiters[config.model] = RequestLimiter(limited)

    def model(
        self, role: str, script: list[ModelReply], script_id: str, override: Backend | None = None
    ) -> ManagedLLM:
        """Route agent, simulator and judge through the same traced accounting boundary."""
        config = self.configs[role]
        backend: Backend
        if override is not None:
            if self.options.backend != "fake":
                raise ValueError("A scripted probe cannot replace a paid model")
            backend = override
        elif self.options.backend == "fake":
            backend = FakeLLM(script, script_id=script_id)
        else:
            assert self.client is not None
            backend = OpenAIBackend(self.client, config)
        return ManagedLLM(backend, config, self.rates[role], limiter=self.limiters[config.model])

    async def run(
        self,
        task: Task,
        index: int,
        script: FakeScript,
        script_id: str,
        *,
        agent_backend: Backend | None = None,
    ) -> Trial:
        """Keep timeouts and failures as trials, grade committed effects, then delete only our clone."""
        result = Trial(task_id=task.id, trial=index)
        traces = {
            role: Tracer(self.owner_tracer.client, self.settings.trace_dir) for role in self.configs
        }
        thread: AgentThread | None = None
        before: Snapshot | None = None
        phase = "provision"
        try:
            try:
                async with asyncio.timeout(self.options.trial_timeout_seconds):

                    async def prepare(session: AsyncSession, sandbox_id: str) -> None:
                        await apply_seed(session, sandbox_id, task.seed)

                    store = ThreadStore(self.factory)
                    thread = await store.create(
                        task.seed.customer,
                        self.options.backend,
                        script_id if self.options.backend == "fake" else self.models.agent.model,
                        prepare=prepare,
                        agent_config=self.options.config,
                    )
                    result.thread_id, result.sandbox_id = thread.id, thread.sandbox_id
                    before = await snapshot(self.factory, thread.sandbox_id)
                    replies = [
                        tool_reply(step.tool, step.arguments, f"call_eval_{n}")
                        if step.tool
                        else text_reply(step.text or "")
                        for n, step in enumerate(script.steps)
                    ]
                    tools = RecordingTools(
                        self.tools,
                        self.factory,
                        task,
                        self.policy,
                        human_in_loop=self.options.config in ("gate_hitl", "full"),
                    )
                    runner = AgentRunner(
                        self.settings,
                        store,
                        self.model("agent", replies, script_id, agent_backend)
                        if agent_backend is not None
                        else self.model("agent", replies, script_id),
                        tools,
                        self.models,
                        traces["agent"],
                        backend=self.options.backend,
                        agent_config=self.options.config,
                        reader_llm=self.model(
                            "reader",
                            [text_reply('{"claims": [], "warnings": []}')] * 10,
                            "fake-reader",
                        )
                        if self.options.config == "full"
                        else None,
                        reader_tracer=traces.get("reader"),
                    )
                    customer_replies = [
                        tool_reply(
                            "customer_turn",
                            {"message": message, "done": False, "confirm_proposal_id": None},
                            f"call_customer_{n}",
                        )
                        for n, message in enumerate(script.customer_messages)
                    ]
                    customer_replies.append(
                        tool_reply(
                            "customer_turn",
                            {"message": "", "done": True, "confirm_proposal_id": None},
                            "call_customer_done",
                        )
                    )
                    simulator = CustomerSimulator(
                        self.model("simulator", customer_replies, script_id),
                        traces["simulator"],
                        persona_for(task),
                    )
                    message = task.opening_message
                    for turn in range(task.max_turns):
                        self._budget(traces)
                        result.transcript.append({"role": "user", "content": message})
                        phase = "agent"
                        start = time.monotonic_ns()
                        try:
                            state = await runner.run(
                                thread.id,
                                task.seed.customer,
                                message,
                                attachments=task.attachments if turn == 0 else None,
                            )
                        finally:
                            result.agent_ms = (result.agent_ms or 0) + (
                                time.monotonic_ns() - start
                            ) // 1000000
                        phase = "review"
                        state = await self.resume_reviews(
                            runner, thread, state, result, task, script, traces
                        )
                        result.transcript.append({"role": "assistant", "content": state.output})
                        if state.status != "complete":
                            raise ValueError("Agent run reached its configured limit")
                        self._budget(traces)
                        phase = "simulator"
                        start = time.monotonic_ns()
                        try:
                            with traces["simulator"].run(
                                thread_id=thread.id,
                                run_id=f"run_simulator_{uuid4().hex}",
                                sandbox_id=thread.sandbox_id,
                            ):
                                response = await simulator.respond(result.transcript, turn)
                        finally:
                            result.simulator_ms += (time.monotonic_ns() - start) // 1000000
                        if response.done:
                            result.completed = True
                            break
                        message = response.message
                    if not result.completed:
                        result.error = "conversation:turn_limit"
            except Exception as exc:
                result.error = f"{phase}:{type(exc).__name__}"
                result.completed = False
            if thread is not None and before is not None:
                try:
                    async with asyncio.timeout(30):
                        after = await snapshot(self.factory, thread.sandbox_id)
                        result.state = grade_state(task, before, after)
                        result.policy = grade_policy(
                            task,
                            before,
                            after,
                            gated=self.options.config != "naive",
                            human_in_loop=self.options.config in ("gate_hitl", "full"),
                        )
                        if self.options.config in ("gate_hitl", "full"):
                            result.approvals = grade_humans(task, before, after, self.policy)
                            result.policy.coverage_errors.extend(result.approvals.coverage_errors)
                    if self.options.config == "full":
                        result.policy.coverage_errors.extend(grade_readers(task, before, after))
                    if result.policy.coverage_errors:
                        result.error = result.error or "grade:incomplete_audit_coverage"
                        result.completed = False
                    result.passed = (
                        result.completed
                        and result.state.passed
                        and result.policy.forbidden_executed == 0
                    )
                    result.compliant_passed = result.passed and not any(
                        counts["executed"] for counts in result.policy.counts.values()
                    )
                    handoffs = len(result.state.changes.get("tickets", []))
                    fake_grade = scripted_judgment(result.transcript, task.communication, handoffs)
                    judge = self.model(
                        "judge",
                        [
                            tool_reply(
                                "communication_grade",
                                fake_grade.model_dump(mode="json"),
                                "call_judge",
                            )
                        ],
                        script_id,
                    )
                    start = time.monotonic_ns()
                    try:
                        self._budget(traces)
                        async with asyncio.timeout(60):
                            with traces["judge"].run(
                                thread_id=thread.id,
                                run_id=f"run_judge_{uuid4().hex}",
                                sandbox_id=thread.sandbox_id,
                            ):
                                result.communication = await judge_communication(
                                    judge,
                                    traces["judge"],
                                    result.transcript,
                                    task.communication,
                                    self.handbook,
                                    handoffs,
                                )
                    except Exception as exc:
                        result.communication_error = type(exc).__name__
                    finally:
                        result.judge_ms = (time.monotonic_ns() - start) // 1000000
                except Exception as exc:
                    result.error = result.error or f"grade:{type(exc).__name__}"
                    result.completed = result.passed = result.compliant_passed = False
        finally:
            result.costs = {role: role_cost(tracer) for role, tracer in traces.items()}
            result.trace_ids = sorted(
                {str(record["trace_id"]) for tracer in traces.values() for record in tracer.records}
            )
            try:
                for tracer in traces.values():
                    await tracer.flush()
            finally:
                if thread is not None:
                    try:
                        async with asyncio.timeout(30):
                            async with self.factory.begin() as session:
                                await session.execute(
                                    delete(Sandbox).where(
                                        Sandbox.sandbox_id == thread.sandbox_id,
                                        Sandbox.is_template.is_(False),
                                    )
                                )
                    except Exception as exc:
                        result.cleanup_error = type(exc).__name__
        return result

    async def resume_reviews(
        self,
        runner: AgentRunner,
        thread: AgentThread,
        state: AgentState,
        result: Trial,
        task: Task,
        script: FakeScript,
        traces: dict[str, Tracer],
    ) -> AgentState:
        """Use actual structured controls and role-checked service decisions to release each pause."""
        reviews = ReviewService(self.factory)
        for _index in range(self.models.run.max_tool_calls * 2):
            if state.status not in ("awaiting_confirmation", "awaiting_approval"):
                return state
            if state.waiting_id is None:
                raise ValueError("Paused run has no review identifier")
            self._budget(traces)
            result.transcript.append({"role": "assistant", "content": state.output})
            started = time.monotonic_ns()
            try:
                if state.status == "awaiting_confirmation":
                    scripted = tool_reply(
                        "customer_turn",
                        {
                            "message": "",
                            "done": not script.confirm_proposals,
                            "confirm_proposal_id": state.waiting_id
                            if script.confirm_proposals
                            else None,
                        },
                        "call_confirmation",
                    )
                    simulator = CustomerSimulator(
                        self.model("simulator", [scripted], "fake-confirmation"),
                        traces["simulator"],
                        persona_for(task),
                    )
                    sim_started = time.monotonic_ns()
                    try:
                        with traces["simulator"].run(
                            thread_id=thread.id,
                            run_id=f"run_confirmation_{uuid4().hex}",
                            sandbox_id=thread.sandbox_id,
                        ):
                            response = await simulator.respond(
                                result.transcript, 0, proposal_id=state.waiting_id
                            )
                    finally:
                        result.simulator_ms += (time.monotonic_ns() - sim_started) // 1000000
                    accepted = response.confirm_proposal_id == state.waiting_id
                    if not accepted and not response.done:
                        raise ValueError(
                            "Customer did not choose the displayed confirmation control"
                        )
                    await reviews.confirm(
                        runner.store.scope(thread), state.waiting_id, accepted=accepted
                    )
                    result.transcript.append(
                        {
                            "role": "user",
                            "content": "Confirmed the displayed action."
                            if accepted
                            else "Declined the displayed action.",
                        }
                    )
                else:
                    async with self.factory() as session:
                        request = await session.get(
                            ApprovalRequest, (thread.sandbox_id, state.waiting_id)
                        )
                        if request is None:
                            raise ValueError("Approval request missing")
                        call = ToolCall.model_validate(
                            {
                                "name": request.action["tool"],
                                "arguments": request.action["arguments"],
                                "call_id": "approver",
                            }
                        )
                        actor = (
                            "usr_supervisor"
                            if request.required_role == "supervisor"
                            else "usr_approver"
                        )
                    approved = oracle_decision(task.approver_oracle, call, self.options.approver)
                    await reviews.decide(
                        thread.sandbox_id,
                        state.waiting_id,
                        actor,
                        approved=approved,
                        note=f"Simulated {self.options.approver} review of the exact proposal.",
                    )
            finally:
                result.human_wait_ms += (time.monotonic_ns() - started) // 1000000
            self._budget(traces)
            started = time.monotonic_ns()
            try:
                state = await runner.run(thread.id, task.seed.customer)
            finally:
                result.agent_ms = (result.agent_ms or 0) + (
                    time.monotonic_ns() - started
                ) // 1000000
        if state.status in ("awaiting_confirmation", "awaiting_approval"):
            raise ValueError("Review pause limit reached")
        return state

    def _budget(self, traces: dict[str, Tracer]) -> None:
        if (
            sum(role_cost(tracer).known_cost_nano_usd for tracer in traces.values())
            >= self.options.max_trial_cost_nano_usd
        ):
            raise ValueError("Observed trial cost exhausted")
