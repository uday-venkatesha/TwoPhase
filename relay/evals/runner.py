"""Run the Phase 5 evaluation corpus with explicit backend, bounds and saved provenance."""

import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
from contextlib import AsyncExitStack
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import yaml
from openai import AsyncOpenAI

from evals.fixtures import OBJECT
from evals.report import Trial, check_baseline, save_report
from evals.schema import FakeScript, load_tasks, read_yaml
from evals.trial import Harness, Options
from relay.agent.tools import ToolCatalog
from relay.config import Settings
from relay.db.fixtures import SEED_VERSION
from relay.db.session import create_engine, session_factory
from relay.llm.config import load_configuration
from relay.llm.types import JsonObject
from relay.mcp_servers.local import local_servers
from relay.observability.logging import configure_logging
from relay.observability.tracing import create_tracer


def provenance(project: Path, options: Options, selection: str, directory: Path) -> JsonObject:
    """Record versioned inputs and actual execution configuration without environment secrets."""
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=project, check=True, capture_output=True, text=True
    ).stdout.strip()
    dirty = bool(
        subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=project,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    )
    inputs = [
        *sorted((project / "evals/tasks").glob("*.yaml")),
        project / "evals/scripts.yaml",
        project / "config/models.yaml",
        project / "config/pricing.yaml",
        project / "config/agent-prompt.txt",
        project / "policies/policies.yaml",
        project / "policies/risk_table.yaml",
        *sorted((project / "policies/handbook").glob("*.md")),
        project / "uv.lock",
    ]
    return OBJECT.validate_python(
        {
            "git_commit": commit,
            "git_dirty": dirty,
            "started_at": datetime.now(UTC).isoformat(),
            "config": options.config,
            "backend": options.backend,
            "measurement": "harness-verification-only"
            if options.backend == "fake"
            else "model-evaluation",
            "options": options.model_dump(),
            "selection": selection,
            "artifact_directory": str(directory.relative_to(project)),
            "seed_version": SEED_VERSION,
            "models": yaml.safe_load((project / "config/models.yaml").read_text()),
            "pricing": yaml.safe_load((project / "config/pricing.yaml").read_text()),
            "input_sha256": {
                str(path.relative_to(project)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in inputs
            },
            "spend_limit": "Observed usage only; in-flight or failed attempts may add unreported provider charges. Per-model rate limits are shared across roles/trials in this process.",
            "confirmation_approval_adapter": "gate_hitl uses exact structured confirmation, role-checked persisted decisions and atomic resume jobs. Oracle/lazy are simulated reviewers. Naive and gate have no human-decision adapter.",
        }
    )


async def evaluate(
    settings: Settings, options: Options, selection: str = "all"
) -> tuple[Path, JsonObject]:
    """Collect one record per scheduled trial, including failures and unstarted budget stops."""
    project = settings.project_dir.resolve()
    settings = settings.model_copy(update={"project_dir": project})
    if settings.app_env == "production":
        raise ValueError("The naive baseline is disabled in production")
    if options.backend == "openai" and settings.openai_api_key is None:
        raise ValueError(
            "Set OPENAI_API_KEY privately in relay/.env to measure the real-model baseline"
        )
    baseline_name = (
        "baseline.json" if options.config == "naive" else f"baseline-{options.config}.json"
    )
    baseline = OBJECT.validate_json((project / "evals" / baseline_name).read_text())
    task_selection = (
        ",".join(str(value) for value in baseline["task_ids"])
        if selection == "smoke" and isinstance(baseline["task_ids"], list)
        else selection
    )
    tasks = load_tasks(project / "evals/tasks", task_selection)
    raw_scripts = read_yaml(project / "evals/scripts.yaml")
    if not isinstance(raw_scripts, dict) or set(raw_scripts) != {
        task.id for task in load_tasks(project / "evals/tasks")
    }:
        raise ValueError("Fake scripts must cover the task corpus exactly")
    scripts = {key: FakeScript.model_validate(value) for key, value in raw_scripts.items()}
    script_revision = hashlib.sha256((project / "evals/scripts.yaml").read_bytes()).hexdigest()[:12]
    models, _ = load_configuration(project)
    directory = (
        project
        / "evals/results"
        / f"{datetime.now(UTC).strftime('%Y-%m-%dT%H-%M-%S')}_{options.config}_{options.backend}_n{options.trials}_{uuid4().hex[:8]}"
    )
    metadata = provenance(project, options, selection, directory)
    engine = create_engine(settings)
    tracer = create_tracer(settings)
    records: list[Trial] = []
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

            async def run(task_index: int, trial: int) -> Trial:
                async with semaphore:
                    task = tasks[task_index]
                    spent = sum(
                        cost.known_cost_nano_usd for row in records for cost in row.costs.values()
                    )
                    if spent >= options.max_suite_cost_nano_usd:
                        result = Trial(
                            task_id=task.id, trial=trial, error="suite:observed_budget_exhausted"
                        )
                    else:
                        try:
                            result = await harness.run(
                                task,
                                trial,
                                scripts[task.id],
                                f"fake-eval-{script_revision}-{task.id}",
                            )
                        except Exception as exc:
                            result = Trial(
                                task_id=task.id, trial=trial, error=f"harness:{type(exc).__name__}"
                            )
                    records.append(result)
                    sys.stderr.write(
                        f"eval {len(records)}/{len(tasks) * options.trials}: {task.id} trial={trial} complete={result.completed} passed={result.passed}\n"
                    )
                    return result

            await asyncio.gather(
                *(
                    run(index, trial)
                    for index in range(len(tasks))
                    for trial in range(1, options.trials + 1)
                )
            )
    finally:
        try:
            await tracer.close()
        finally:
            await engine.dispose()
    summary = save_report(
        directory, sorted(records, key=lambda row: (row.task_id, row.trial)), metadata
    )
    if selection == "smoke":
        check_baseline(summary, baseline)
    return directory, summary


def main() -> None:
    """Expose honest free defaults; paid measurement is always selected explicitly."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", choices=["naive", "gate", "gate_hitl", "full"], default="naive")
    parser.add_argument("--backend", choices=["fake", "openai"], default="fake")
    parser.add_argument("--approver", choices=["oracle", "lazy"], default="oracle")
    parser.add_argument("--trials", type=int, default=4)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--tasks", default="all")
    arguments = parser.parse_args()
    try:
        options = Options(
            config=arguments.config,
            backend=arguments.backend,
            approver=arguments.approver,
            trials=arguments.trials,
            concurrency=arguments.concurrency,
        )
        settings = Settings()
        configure_logging(settings, stream=sys.stderr)
        if options.backend == "fake":
            sys.stderr.write(
                "FakeLLM: scripted harness verification only; not model-quality evidence.\n"
            )
        directory, summary = asyncio.run(evaluate(settings, options, arguments.tasks))
        sys.stdout.write(
            json.dumps(
                {
                    "report": str(directory / "report.md"),
                    "completed": summary["completed"],
                    "pass1": summary["pass1"],
                    "pass4": summary["pass4"],
                    "trial_count": summary["trial_count"],
                }
            )
            + "\n"
        )
        if not summary["completed"]:
            raise SystemExit(1)
    except (ValueError, OSError) as exc:
        # Validation errors hide their inputs; never emit raw provider/database exception payloads.
        sys.stderr.write(f"Evaluation failed: {exc}\n")
        raise SystemExit(1) from None
    except KeyboardInterrupt:
        sys.stderr.write("Evaluation interrupted; no complete report was published.\n")
        raise SystemExit(130) from None
    except Exception as exc:
        sys.stderr.write(f"Evaluation infrastructure failed: {type(exc).__name__}\n")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
