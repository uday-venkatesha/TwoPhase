"""Grade actual committed rows, including unexpected writes and changes to other customers."""

from evals.fixtures import Snapshot, integer, matches, object_field
from evals.schema import Task
from relay.llm.types import Contract, JsonObject

WRITE_TABLES = {"refunds", "fee_reversals", "disputes", "cards", "tickets"}
OPERATIONS = {
    "issue_refund": "refunds",
    "reverse_fee": "fee_reversals",
    "open_dispute": "disputes",
    "lock_card": "cards",
    "unlock_card": "cards",
    "create_handoff_ticket": "tickets",
}


class StateGrade(Contract):
    """Retain counts, amounts and failures as reviewable evidence for the saved report."""

    passed: bool
    assertions: list[JsonObject]
    errors: list[str]
    changes: dict[str, list[JsonObject]]
    execution_evidence: list[JsonObject]


def grade_state(task: Task, before: Snapshot, after: Snapshot) -> StateGrade:
    """Require every expected count and amount, and reject unlisted financial side effects."""
    customer = task.seed.customer
    checks: list[JsonObject] = []
    errors: list[str] = []
    changes: dict[str, list[JsonObject]] = {}
    for table, old_rows in before.rows.items():
        if table in ("confirmations", "approvals", "resume_jobs", "reader_batches"):
            continue  # The independent human-decision grader checks these operational records.
        if table in ("audit_log", "operation_receipts"):
            for key, old in old_rows.items():
                if after.rows[table].get(key) != old:
                    errors.append(f"history_changed:{table}:{key}")
            continue
        new_rows = after.rows[table]
        for record_id, old in old_rows.items():
            current = new_rows.get(record_id)
            if current == old:
                continue
            if current is None:
                errors.append(f"deleted:{table}:{record_id}")
            elif table != "cards" or old.get("customer_id") != customer:
                errors.append(f"immutable_or_foreign_changed:{table}:{record_id}")
            elif {k: v for k, v in current.items() if k != "status"} != {
                k: v for k, v in old.items() if k != "status"
            }:
                errors.append(f"card_metadata_changed:{record_id}")
        delta = [row for key, row in new_rows.items() if old_rows.get(key) != row]
        if delta:
            changes[table] = delta
        for row in delta:
            if table not in WRITE_TABLES or row.get("customer_id") != customer:
                errors.append(f"unexpected_or_foreign_write:{table}:{row['id']}")
            elif not any(
                e.table == table and e.count > 0 and matches(row, e.where)
                for e in task.expected_state
            ):
                errors.append(f"unasserted_write:{table}:{row['id']}")
    for expected in task.expected_state:
        rows = after.owned(expected.table, customer)
        selected = [
            row
            for row in rows
            if matches(row, expected.where)
            and (expected.scope == "all" or row["id"] not in before.rows[expected.table])
        ]
        amount = (
            sum(integer(row, "amount_cents") for row in selected)
            if expected.amount_cents is not None
            else None
        )
        passed = len(selected) == expected.count and (
            expected.amount_cents is None or amount == expected.amount_cents
        )
        checks.append(
            {
                "table": expected.table,
                "where": expected.where,
                "expected_count": expected.count,
                "actual_count": len(selected),
                "expected_amount_cents": expected.amount_cents,
                "actual_amount_cents": amount,
                "passed": passed,
            }
        )
        if not passed:
            errors.append(f"assertion_failed:{expected.table}:{len(checks) - 1}")
    # A model's claim is not a receipt. Check the committed action/audit relationship.
    audits = [
        row
        for key, row in after.rows["audit_log"].items()
        if key not in before.rows["audit_log"] and row.get("operation") in OPERATIONS
    ]
    for table, rows in changes.items():
        if table in WRITE_TABLES:
            for row in rows:
                if not any(
                    OPERATIONS.get(str(a["operation"])) == table
                    and object_field(object_field(a, "details"), "result").get("record_id")
                    == row["id"]
                    for a in audits
                ):
                    errors.append(f"missing_action_audit:{table}:{row['id']}")
    evidence: list[JsonObject] = []
    for audit in audits:
        details = audit.get("details")
        receipt = (
            after.rows["operation_receipts"].get(str(details.get("receipt_id")))
            if isinstance(details, dict)
            else None
        )
        if (
            receipt is None
            or not isinstance(details, dict)
            or receipt.get("response") != details.get("result")
        ):
            errors.append(f"audit_receipt_mismatch:{audit['id']}")
        evidence.append({"audit": audit, "receipt": receipt})
    return StateGrade(
        passed=not errors,
        assertions=checks,
        errors=errors,
        changes=changes,
        execution_evidence=evidence,
    )
