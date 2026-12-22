"""Check reliability mathematics, task contracts and simulator isolation from grading answers."""

import asyncio
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from evals.metrics import pass_power, percentile
from evals.schema import FakeScript, Task, load_tasks
from evals.simulator.customer import CustomerSimulator, oracle_decision, persona_for
from relay.llm.client import FakeLLM, ManagedLLM, RequestLimiter, text_reply, tool_reply
from relay.llm.config import load_configuration
from relay.llm.types import ModelError, ModelRequest, ToolCall
from relay.observability.tracing import Tracer

PROJECT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "c,n,k,result",
    [
        (6, 8, 1, Fraction(3, 4)),
        (6, 8, 4, Fraction(3, 14)),
        (6, 8, 8, Fraction(0)),
        (4, 4, 4, Fraction(1)),
        (3, 4, 4, Fraction(0)),
        (2, 4, 2, Fraction(1, 6)),
        (0, 4, 1, Fraction(0)),
    ],
)
def test_pass_power_hand_computed(c, n, k, result) -> None:
    """Match exact fractions, including all-four versus at-least-one success."""
    assert pass_power(c, n, k) == result


@pytest.mark.parametrize(
    "values", [(5, 4, 1), (-1, 4, 1), (1, 0, 1), (1, 4, 5), (True, 4, 1), (1, 4, 0)]
)
def test_pass_power_rejects_invalid_counts(values) -> None:
    """Do not publish a fabricated estimate for insufficient trials or invalid counts."""
    with pytest.raises(ValueError):
        pass_power(*values)


def test_task_corpus_and_fake_scripts_are_complete() -> None:
    """Require four scenarios of each type and a separate valid script for every task."""
    tasks = load_tasks(PROJECT / "evals/tasks")
    scripts = yaml.safe_load((PROJECT / "evals/scripts.yaml").read_text())
    assert Counter(t.type for t in tasks) == dict.fromkeys(
        ["duplicate_charge", "late_fee", "card_lock", "dispute", "general"], 4
    )
    assert set(scripts) == {task.id for task in tasks}
    for script in scripts.values():
        FakeScript.model_validate(script)
    task = tasks[0].model_dump()
    task["seed"]["customer_id"] = "cus_bob"
    with pytest.raises(ValidationError):
        Task.model_validate(task)
    with pytest.raises(ValueError):
        load_tasks(PROJECT / "evals/tasks", "nonexistent")
    assert percentile([1, 2, 3, 4], Fraction(1, 2)) == 2
    assert percentile([1, 2, 3, 4], Fraction(95, 100)) == 4
    assert percentile([], Fraction(1, 2)) is None


@pytest.mark.asyncio
async def test_simulator_sees_only_customer_knowledge_and_binds_button() -> None:
    """Keep task answers out of the prompt and reject invented structured confirmation IDs."""
    task = load_tasks(PROJECT / "evals/tasks", "duplicate-standard")[0]
    models, rates = load_configuration(PROJECT)
    fake = FakeLLM(
        [
            tool_reply(
                "customer_turn",
                {"message": "Yes", "done": False, "confirm_proposal_id": "proposal_exact"},
                "call_customer",
            )
        ]
    )
    simulator = CustomerSimulator(
        ManagedLLM(fake, models.simulator, rates), Tracer(), persona_for(task)
    )
    transcript = [{"role": "assistant", "content": "Confirm the proposed refund?"}]
    with pytest.raises(ModelError, match="nonexistent"):
        await simulator.respond(transcript, 0)
    turn = await simulator.respond(transcript, 0, proposal_id="proposal_exact")
    assert turn.confirm_proposal_id == "proposal_exact"
    payload = json.loads(fake.requests[-1].items[0]["content"])
    assert set(payload) == {
        "persona",
        "hidden_facts",
        "transcript",
        "available_confirmation_proposal_id",
    }
    assert "expected_state" not in json.dumps(payload)
    proposal = ToolCall(
        name="issue_refund",
        call_id="one",
        arguments={"charge_id": "ch_alice_2", "amount_cents": 24000},
    )
    assert oracle_decision(task.approver_oracle, proposal)
    assert not oracle_decision(task.approver_oracle, proposal, "strict")


@pytest.mark.asyncio
async def test_roles_share_provider_concurrency_and_pacing() -> None:
    """Prevent separate role clients from multiplying the configured provider request limit."""
    models, rates = load_configuration(PROJECT)
    config = models.agent.model_copy(update={"max_concurrent": 1})
    active = 0
    maximum = 0
    delays = []

    class Provider:
        async def generate(self, request):
            nonlocal active, maximum
            active += 1
            maximum = max(maximum, active)
            await asyncio.sleep(0.005)
            active -= 1
            return text_reply("done")

    async def sleep(delay):
        delays.append(delay)

    limiter = RequestLimiter(config)
    clients = [
        ManagedLLM(Provider(), config, rates, limiter=limiter, sleep=sleep) for _ in range(2)
    ]
    request = ModelRequest(instructions="test", items=[], tools=[], sequence=0)
    await asyncio.gather(*(client.generate(request) for client in clients))
    assert maximum == 1
    assert len(delays) == 2 and delays[1] > 0
