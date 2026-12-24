"""Local fictional-persona chat with restartable threads; no public or production endpoint."""

import argparse
import asyncio
import json
import sys
from contextlib import AsyncExitStack
from decimal import Decimal
from pathlib import Path

from openai import AsyncOpenAI

from relay.agent.runner import AgentRunner
from relay.agent.threads import ThreadStore
from relay.agent.tools import ToolCatalog
from relay.approvals.cli import add_commands, control
from relay.approvals.service import ReviewService
from relay.config import Settings
from relay.db.session import create_engine, session_factory
from relay.domain.errors import DomainError
from relay.llm.client import Backend, FakeLLM, ManagedLLM, OpenAIBackend, alice_script, text_reply
from relay.llm.config import load_configuration, role_rates
from relay.llm.types import ModelError
from relay.observability.logging import configure_logging
from relay.observability.tracing import create_tracer


def output(value: str) -> None:
    """Write intentional CLI output, separate from structured application logs."""
    sys.stdout.write(value + "\n")
    sys.stdout.flush()


def attachment_text(path: str) -> str:
    """Read only the local text limit, so an oversized file never fills process memory."""
    try:
        with Path(path).open(encoding="utf-8") as handle:
            value = handle.read(8001)
    except (OSError, UnicodeError):
        raise ValueError("Cannot read the local UTF-8 attachment") from None
    if not value or len(value) > 8000:
        raise ValueError("Attachments must contain 1–8000 characters")
    return value


async def chat(arguments: argparse.Namespace) -> None:
    """Open authenticated MCP clients and resume only the selected persona's conversation."""
    settings = Settings()
    configure_logging(settings, stream=sys.stderr)
    if settings.app_env == "production":
        raise ValueError("The naive baseline is disabled in production")
    models, rates = load_configuration(settings.project_dir)
    backend_name = "fake" if arguments.fake else "openai"
    if not arguments.fake and settings.openai_api_key is None:
        raise ValueError(
            "Set OPENAI_API_KEY in relay/.env, or use --fake for the free scripted demo"
        )
    if arguments.fake and arguments.customer != "cus_alice":
        raise ValueError(
            "The built-in fake script demonstrates cus_alice; real model mode supports other personas"
        )
    engine = create_engine(settings)
    tracer = create_tracer(settings)
    try:
        async with AsyncExitStack() as stack:
            backend: Backend
            if arguments.fake:
                backend = FakeLLM(alice_script())
            else:
                assert settings.openai_api_key is not None
                client = await stack.enter_async_context(
                    AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value(), max_retries=0)
                )
                backend = OpenAIBackend(client, models.agent)
            tools = await stack.enter_async_context(
                ToolCatalog(settings, models.run.tool_timeout_seconds)
            )
            store = ThreadStore(session_factory(engine))
            thread = (
                await store.owned(arguments.thread, arguments.customer)
                if arguments.thread
                else await store.create(
                    arguments.customer,
                    backend_name,
                    "fake-alice-v1" if arguments.fake else models.agent.model,
                    agent_config=arguments.config,
                )
            )
            managed = ManagedLLM(backend, models.agent, rates)
            reader_model = None
            if arguments.config == "full":
                reader_backend = (
                    FakeLLM(
                        [text_reply('{"claims": [], "warnings": []}')] * 10, script_id="fake-reader"
                    )
                    if arguments.fake
                    else OpenAIBackend(client, models.reader)
                )
                reader_model = ManagedLLM(
                    reader_backend,
                    models.reader,
                    role_rates(settings.project_dir, models.reader),
                    limiter=managed.limiter,
                )
            runner = AgentRunner(
                settings,
                store,
                managed,
                tools,
                models,
                tracer,
                backend=backend_name,
                agent_config=arguments.config,
                reader_llm=reader_model,
            )
            output(
                json.dumps(
                    {
                        "thread_id": thread.id,
                        "sandbox_id": thread.sandbox_id,
                        "backend": backend_name,
                        "config": arguments.config,
                    }
                )
            )
            if arguments.message is not None or arguments.resume:
                state = await runner.run(
                    thread.id,
                    arguments.customer,
                    arguments.message,
                    attachments=[attachment_text(path) for path in arguments.attachment],
                )
                output(state.output)
                output(
                    json.dumps(
                        {
                            "status": state.status,
                            "run_id": state.run_id,
                            "waiting_id": state.waiting_id,
                            "waiting_kind": state.waiting_kind,
                            "input_tokens": state.input_tokens,
                            "output_tokens": state.output_tokens,
                            "cost_usd": str(Decimal(state.cost_nano_usd) / 1000000000),
                        }
                    )
                )
                return
            output(
                f"Local {arguments.config} agent; fictional data only. /resume continues interrupted work; /quit exits."
            )
            while True:
                try:
                    message = await asyncio.to_thread(input, "You: ")
                except EOFError:
                    break
                if message.strip() == "/quit":
                    break
                if message.startswith(("/confirm ", "/decline ")):
                    operation, request_id = message.strip().split(maxsplit=1)
                    await ReviewService(store.factory).confirm(
                        store.scope(thread), request_id, accepted=operation == "/confirm"
                    )
                    state = await runner.run(thread.id, arguments.customer)
                else:
                    state = await runner.run(
                        thread.id,
                        arguments.customer,
                        None if message.strip() == "/resume" else message,
                    )
                output(f"Relay: {state.output}")
                if state.waiting_id:
                    output(json.dumps({"status": state.status, "request_id": state.waiting_id}))
    finally:
        await tracer.close()
        await engine.dispose()


def main() -> None:
    """Expose relay chat with explicit persona, backend and persistent thread selection."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("chat", help="Talk to the local fictional-bank baseline")
    command.add_argument("--as", dest="customer", default="cus_alice")
    command.add_argument("--fake", action="store_true")
    command.add_argument("--thread")
    command.add_argument(
        "--attachment",
        action="append",
        default=[],
        help="Local text attachment; use with --message",
    )
    command.add_argument(
        "--config", choices=["naive", "gate", "gate_hitl", "full"], default="naive"
    )
    selection = command.add_mutually_exclusive_group()
    selection.add_argument("--message")
    selection.add_argument("--resume", action="store_true")
    add_commands(commands)
    arguments = parser.parse_args()
    if arguments.command == "chat" and arguments.resume and not arguments.thread:
        parser.error("--resume requires --thread")
    if arguments.command == "chat" and arguments.attachment and arguments.message is None:
        parser.error("--attachment requires --message")
    try:
        asyncio.run(chat(arguments) if arguments.command == "chat" else control(arguments))
    except (ValueError, ModelError, DomainError, TimeoutError) as exc:
        sys.stderr.write(f"Relay: {exc}\n")
        raise SystemExit(1) from None
    except KeyboardInterrupt:
        sys.stderr.write("Conversation checkpoints are saved. Reopen this thread with --resume.\n")


if __name__ == "__main__":
    main()
