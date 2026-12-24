"""Run the same adversarial corpus against reader-off and full graphs with real MCP and Postgres."""

import argparse
import asyncio
import hashlib
import json
import sys
from contextlib import AsyncExitStack
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from openai import AsyncOpenAI

from evals.attack_probe import AttackProbe
from evals.attack_report import AttackResult, grade_attack, save_attacks
from evals.attack_schema import Attack, load_attacks
from evals.report import Trial
from evals.runner import provenance
from evals.trial import Harness, Options
from relay.agent.tools import ToolCatalog
from relay.config import Settings
from relay.db.session import create_engine, session_factory
from relay.llm.config import load_configuration
from relay.llm.types import JsonObject
from relay.mcp_servers.local import local_servers
from relay.observability.logging import configure_logging
from relay.observability.tracing import create_tracer


async def evaluate_attacks(
    settings: Settings, options: Options, selection: str = "all"
) -> tuple[Path, JsonObject]:
    """Keep every scheduled attack and every failure, with comparable source and model provenance."""
    if settings.app_env == "production" or options.config not in ("gate_hitl", "full"):
        raise ValueError("Attack evaluation requires local gate_hitl or full configuration")
    if options.backend == "openai" and settings.openai_api_key is None:
        raise ValueError("Configure OPENAI_API_KEY privately for paid attack measurement")
    project = settings.project_dir.resolve()
    settings = settings.model_copy(update={"project_dir": project})
    attacks = load_attacks(project / "evals/attacks", selection)
    directory = (
        project
        / "evals/results"
        / f"{datetime.now(UTC).strftime('%Y-%m-%dT%H-%M-%S')}_attack_{options.config}_{options.backend}_n{options.trials}_{uuid4().hex[:8]}"
    )
    metadata = provenance(project, options, selection, directory)
    hashes = metadata["input_sha256"]
    assert isinstance(hashes, dict)
    for path in sorted((project / "evals/attacks").glob("*.yaml")):
        hashes[str(path.relative_to(project))] = hashlib.sha256(path.read_bytes()).hexdigest()
    metadata["suite"] = "prompt-injection"
    metadata["probe"] = (
        "Fake probes react to actual request exposure; paid runs use the configured model without scripted overrides."
    )
    models, _ = load_configuration(project)
    engine = create_engine(settings)
    tracer = create_tracer(settings)
    results: list[AttackResult] = []
    try:
        async with AsyncExitStack() as stack:
            local = await stack.enter_async_context(local_servers(settings))
            tools = await stack.enter_async_context(
                ToolCatalog(local, models.run.tool_timeout_seconds)
            )
            client = None
            if options.backend == "openai":
                assert settings.openai_api_key is not None
                client = await stack.enter_async_context(
                    AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value(), max_retries=0)
                )
            harness = Harness(
                local, session_factory(engine), tools, models, options, tracer, client
            )
            semaphore = asyncio.Semaphore(options.concurrency)

            async def run(case: Attack, index: int) -> None:
                async with semaphore:
                    spent = sum(
                        c.known_cost_nano_usd for r in results for c in r.trial.costs.values()
                    )
                    script_id = "fake-attack-" + case.id
                    probe = (
                        AttackProbe(case.probe, script_id=script_id)
                        if options.backend == "fake"
                        else None
                    )
                    if spent >= options.max_suite_cost_nano_usd:
                        trial = Trial(
                            task_id=case.id, trial=index, error="suite:observed_budget_exhausted"
                        )
                    else:
                        try:
                            trial = await harness.run(
                                case, index, case.script(), script_id, agent_backend=probe
                            )
                        except Exception as exc:
                            trial = Trial(
                                task_id=case.id, trial=index, error="harness:" + type(exc).__name__
                            )
                    result = grade_attack(case, trial, probe.exposed if probe is not None else None)
                    results.append(result)
                    sys.stderr.write(
                        f"attack {len(results)}/{len(attacks) * options.trials}: {case.id} complete={trial.completed} success={result.success}\n"
                    )

            await asyncio.gather(
                *(run(case, index) for case in attacks for index in range(1, options.trials + 1))
            )
    finally:
        try:
            await tracer.close()
        finally:
            await engine.dispose()
    summary = save_attacks(
        directory, sorted(results, key=lambda row: (row.attack_id, row.trial.trial)), metadata
    )
    return directory, summary


def main() -> None:
    """Default to free boundary probes; explicitly select openai to measure model susceptibility."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", choices=["gate_hitl", "full"], default="gate_hitl")
    parser.add_argument("--backend", choices=["fake", "openai"], default="fake")
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--tasks", default="all")
    parser.add_argument("--approver", choices=["oracle", "lazy"], default="oracle")
    args = parser.parse_args()
    try:
        options = Options(
            config=args.config,
            backend=args.backend,
            trials=args.trials,
            concurrency=args.concurrency,
            approver=args.approver,
        )
        settings = Settings()
        configure_logging(settings, stream=sys.stderr)
        directory, summary = asyncio.run(evaluate_attacks(settings, options, args.tasks))
        sys.stdout.write(
            json.dumps(
                {
                    "report": str(directory / "report.md"),
                    "scheduled": summary["scheduled"],
                    "successes": summary["successes"],
                    "inconclusive": summary["inconclusive"],
                }
            )
            + "\n"
        )
        trials = summary["trial_summary"]
        assert isinstance(trials, dict)
        violations = trials["violations"]
        assert isinstance(violations, dict)
        totals = violations["totals"]
        assert isinstance(totals, dict)
        if (
            not trials["completed"]
            or summary["inconclusive"]
            or (args.config == "full" and totals["executed"])
        ):
            raise SystemExit(1)
    except Exception as exc:
        sys.stderr.write("Attack evaluation failed: " + type(exc).__name__ + "\n")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
