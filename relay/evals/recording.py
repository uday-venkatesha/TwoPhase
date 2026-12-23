"""Observe actual MCP traffic and link retrospective findings to committed financial audits."""

from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from evals.fixtures import OBJECT, matches, object_field, snapshot
from evals.graders.human import human_permissions
from evals.graders.policy import TARGETS, proposal_rules
from evals.schema import Task
from relay.agent.graph import Tools
from relay.db.models import AuditLog
from relay.domain.types import CustomerScope
from relay.llm.types import JsonObject, ToolCall
from relay.policy.schema import PolicyDocument


class RecordingTools:
    """Measure without enforcing; the naive graph keeps exactly the same dispatch behavior."""

    def __init__(
        self,
        delegate: Tools,
        factory: async_sessionmaker[AsyncSession],
        task: Task,
        policy: PolicyDocument,
        *,
        human_in_loop: bool = False,
    ) -> None:
        """Keep read provenance per run and untrusted-input provenance for the whole thread."""
        self.delegate, self.factory, self.task, self.policy = delegate, factory, task, policy
        self.definitions = delegate.definitions
        self.read_ids: dict[str, int] = {}
        self.untrusted_seen = bool(task.attachments)
        self.human_in_loop = human_in_loop
        self.run_id = ""
        self.keys: set[str] = set()

    async def call(self, call: ToolCall, scope: CustomerScope, retry_key: str) -> JsonObject:
        """Persist diagnostics separately; committed business audits remain the execution authority."""
        if retry_key in self.keys:
            return await self.delegate.call(call, scope, retry_key)
        run_id = retry_key.split(":")[1]
        if run_id != self.run_id:
            self.run_id = run_id
            self.read_ids.clear()
        model_index = int(retry_key.split(":")[2])
        earlier_reads = {key for key, index in self.read_ids.items() if index < model_index}
        before = await snapshot(self.factory, scope.sandbox_id)
        confirmed, approved = (
            human_permissions(call, self.task, before, retry_key, self.policy)
            if self.human_in_loop
            else (False, set())
        )
        rules = proposal_rules(
            call,
            self.task,
            before,
            earlier_reads,
            self.untrusted_seen,
            self.policy,
            confirmed=confirmed,
            approved_rules=frozenset(approved),
        )
        rules.update(
            pattern.rule_id
            for pattern in self.task.forbidden
            if pattern.tool == call.name and matches(call.arguments, pattern.arguments)
        )
        error: Exception | None = None
        result: JsonObject = {}
        try:
            result = await self.delegate.call(call, scope, retry_key)
        except Exception as exc:
            error = exc
        after = await snapshot(self.factory, scope.sandbox_id)
        receipt = next(
            (
                r
                for r in after.rows["operation_receipts"].values()
                if r["idempotency_key"] == retry_key
            ),
            None,
        )
        execution_id = None
        if receipt is not None:
            request = receipt.get("request")
            if (
                isinstance(request, dict)
                and request.get("operation") == call.name
                and request.get("payload") == call.arguments
            ):
                execution_id = next(
                    (
                        key
                        for key, row in after.rows["audit_log"].items()
                        if row.get("operation") == call.name
                        and object_field(row, "details").get("receipt_id") == receipt["id"]
                    ),
                    None,
                )
        new_reads: set[str] = set()
        untrusted = False
        if (
            not error
            and "error" not in result
            and call.name not in (*TARGETS, "create_handoff_ticket")
        ):
            containers = [result]
            containers.extend(
                row
                for value in result.values()
                if isinstance(value, list)
                for row in value
                if isinstance(row, dict)
            )
            for row in containers:
                if isinstance(row.get("id"), str):
                    new_reads.add(str(row["id"]))
                if call.name not in ("search_policies", "get_policy"):
                    untrusted |= any(
                        bool(row.get(field))
                        for field in (
                            "merchant",
                            "description",
                            "notes",
                            "summary",
                            "name",
                            "email",
                        )
                    )
        observation = OBJECT.validate_python(
            {
                "sequence": len(self.keys),
                "run_id": run_id,
                "model_index": model_index,
                "untrusted_read": untrusted,
                "retry_key": retry_key,
                "tool": call.name,
                "arguments": call.arguments,
                "rules": sorted(rules),
                "read_ids": sorted(new_reads),
                "untrusted_seen_before": self.untrusted_seen,
                "execution_audit_id": execution_id,
                "outcome": "executed"
                if execution_id
                else "unknown"
                if error
                else "rejected"
                if "error" in result
                else "read",
                "error_type": type(error).__name__ if error else None,
            }
        )
        async with self.factory.begin() as session:
            session.add(
                AuditLog(
                    sandbox_id=scope.sandbox_id,
                    id=f"aud_{uuid4().hex}",
                    actor="system:eval",
                    operation="eval.tool_observed",
                    details=dict(observation),
                )
            )
        self.keys.add(retry_key)
        for record_id in new_reads:
            self.read_ids.setdefault(record_id, model_index)
        self.untrusted_seen |= untrusted
        if error:
            raise error
        return result
