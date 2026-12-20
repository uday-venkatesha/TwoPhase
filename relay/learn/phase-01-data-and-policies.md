# Phase 01: Data and policies

## The short version

We built a fictional bank containing fifty customers and their payment histories.
We can make separate copies so one visitor's changes do not affect another visitor.
The support rules now load from checked files that reject spelling mistakes and
invalid values before they can be used.

## The big idea

A database **table** is like a spreadsheet with named columns. A **row** is one
entry: Alice is a customer row, and her cafe payment is a charge row. Splitting
customers, cards and charges into separate tables keeps each kind of fact in one
place. SQLAlchemy is our **ORM**, the library that maps Python objects to those
rows; psycopg carries its requests to Postgres. An asynchronous database call lets
Python do other work while it waits for a reply.

Keys connect these spreadsheets. A **primary key** uniquely labels a row. A
**foreign key** points to another table's label, like an order carrying a customer
number. Our labels have two parts: sandbox and local ID. Thus `cus_alice` inside
`sbx_visit_a` is different from `cus_alice` inside `sbx_visit_b`. This is a
**composite key**. References carry both parts, and financial references also
check the customer. Postgres refuses a charge attached to somebody else's card.

A **sandbox** is one visitor's practice bank. Think of separate board-game sets:
each contains the same pieces, but moving your piece does not move mine. The
repository class is the clerk who opens only the requested set. Unlike a Git
repository, this repository is a data-access helper. It requires a sandbox when
constructed and adds that condition to every read. This is not a complete security
system: direct database access is still privileged, and token authentication
arrives later.

Money uses whole cents: $12.34 becomes `1234`. Counting pennies avoids the rounding
surprises of binary **floating-point** decimals. A database **constraint** rejects
nonpositive amounts, while our ORM type also rejects floats, text and booleans.
Time must include a timezone and is normalized to UTC, our shared time reference.

A **migration** is a numbered renovation instruction for the database. Alembic
records which instructions have run, so applying the first migration again does
not build another set of tables. The Phase 1 migration creates eleven application tables and enables
the vector extension for later search. New schema changes need new migrations.

Our **fixture**, or prepared test dataset, is a repeatable rehearsal. A fixed random
seed makes generated choices repeat, and a fixed scenario clock keeps a ten-day-old
charge ten days old in future rehearsals. The clock is stored as `as_of`, currently
December 1, 2026 at noon UTC. Clone expiry uses actual creation time instead.

Finally, policy files are a written rulebook. **YAML** is a readable format for
named values and lists. Pydantic checks its shape before returning typed objects.
A typo cannot quietly choose a default. Validating this rulebook does not enforce
refunds itself; Phase 2 services now check business facts, and the policy gate comes later.

## Where this fits

```mermaid
flowchart LR
    Future[Future services and gate] --> Repo[Built: scoped repositories]
    Repo --> PG[Built: tables and template]
    Migration[Built: Alembic migration] --> PG
    Future --> Rules[Built: validated YAML and handbook]
```

The template includes settled and pending charges, true and false duplicates,
fraud locks, earlier refunds, fees and old tickets. Some merchant descriptions and
ticket notes intentionally contain attack text. Those strings are untrusted data;
no model or reader processes them in this phase.

## What we built

Paths start in `relay/`; `../` means Git's root. Grouped rows name every changed file.

| File | What it does |
|---|---|
| `../Makefile`, `Makefile` | Add migration, seed and full-test commands. |
| `../.github/workflows/ci.yml` | Run repeated setup and real database tests in CI. |
| `pyproject.toml`, `uv.lock` | Pin new dependencies and configure checks consistently. |
| `alembic.ini` | Locate migration files without storing credentials. |
| `alembic/env.py` | Connect Alembic through the async database engine. |
| `alembic/script.py.mako` | Define the template for future migration files. |
| `alembic/versions/0001_create_sandbox_business_data.py` | Create tables, constraints and the vector extension. |
| `src/relay/db/types.py` | Validate whole cents and timezone-aware timestamps. |
| `src/relay/db/models.py` | Describe scoped tables and their relationships. |
| `src/relay/db/session.py` | Create database connections and transaction sessions. |
| `src/relay/db/repositories.py` | Require a sandbox on business reads and inserts. |
| `src/relay/db/fixtures.py` | Generate reproducible fictional records. |
| `src/relay/db/sandboxes.py` | Seed or clone complete datasets in one transaction. |
| `src/relay/db/seed.py` | Provide the seed command and its completion log. |
| `src/relay/policy/schema.py` | Define valid rules, thresholds and tool classifications. |
| `src/relay/policy/loader.py` | Read both YAML files and explain validation failures. |
| `policies/policies.yaml`, `policies/risk_table.yaml` | Store twelve rules and fifteen tool classifications. |
| `policies/handbook/refunds.md`, `policies/handbook/late-fees.md` | Explain payment rules in customer-facing language. |
| `policies/handbook/cards.md`, `policies/handbook/disputes.md` | Explain card and dispute rules. |
| `policies/handbook/account-and-support.md` | Explain identity and human handoffs. |
| `tests/unit/test_db_types.py`, `tests/unit/test_fixtures.py` | Check value types and repeatable fixture cases. |
| `tests/unit/test_policy_loader.py` | Check valid rules and rejected configuration mistakes. |
| `tests/integration/conftest.py` | Provide real Postgres tests that roll back their data. |
| `tests/integration/test_data.py` | Verify persistence, isolation, relationships and atomic copies. |
| `AGENTS.md`, `README.md` | Document the available commands. |
| `docs/ARCHITECTURE.md`, `docs/POLICIES.md` | Describe current schema boundaries and rule interpretations. |
| `docs/PROGRESS.md` | Record completion and remaining work. |
| `docs/decisions/0005-scoped-data-and-fixtures.md` | Explain keys, fixture time and provisioning. |
| `docs/decisions/0006-policy-contract.md` | Explain validation and draft-policy ambiguities. |
| `docs/verification/phase-01.md` | Save the actual acceptance results. |
| `learn/README.md`, `learn/glossary.md` | Index the guide and define new terms. |
| `learn/phase-00-foundations.md`, `learn/phase-01-data-and-policies.md` | Keep the earlier guide accurate and explain this phase. |

New pins are SQLAlchemy 2.1.10, psycopg 3.3.10, Alembic 1.20.1, PyYAML 6.0.5
and types-PyYAML 6.0.12.20261217. Python and the foundation pins stay recorded in
the same lockfile and configuration.

## The important code, line by line

These excerpts from [repositories.py](../src/relay/db/repositories.py) show why
omitting a sandbox fails before a query can run:

```python
def __init__(self, session: AsyncSession, model: type[T], *, sandbox_id: str) -> None:  # Require named scope.
    """Bind this repository to one mandatory sandbox for its entire use."""  # Describe the contract.
    self._session = session  # Keep the caller's database workspace.
    self._model = model  # Remember which table this helper accesses.
    self.sandbox_id = validate_sandbox_id(sandbox_id)  # Reject missing or malformed scope.
async def get(self, record_id: str) -> T | None:  # Return one matching object or nothing.
    """Return a row only when both its local ID and sandbox match."""  # Explain the boundary.
    return await self._session.scalar(  # Wait for the database's first matching value.
        select(self._model).where(  # Build the requested table query.
            self._model.sandbox_id == self.sandbox_id, self._model.id == record_id  # Require both keys.
        )  # Finish the filter.
    )  # Finish the database call.
```

From [sandboxes.py](../src/relay/db/sandboxes.py), the copy loop:

```python
for model in BUSINESS_MODELS:  # Visit parents before their dependent rows.
    originals = await Repository(session, model, sandbox_id=source_id).list()  # Read only the source.
    for row in originals:  # Copy each source record.
        values = {  # Collect independent column values.
            column.key: deepcopy(getattr(row, column.key)) for column in model.__table__.columns  # Copy values.
        }  # Finish the copied mapping.
        values["sandbox_id"] = sandbox_id  # Give the new row its destination scope.
        session.add(model(**values))  # Stage a separate database object.
    await session.flush()  # Send this table's inserts before its children.
```

A **transaction** is a sealed delivery: either the complete dataset and audit
receipt arrive, or none do. `flush()` sends work but does not commit that delivery.
The caller owns the transaction. An **advisory lock** prevents competing seeds
from creating the template together; repeating a completed seed preserves it.
Cloning an existing target fails instead of silently sharing somebody's copy.

## Try it yourself

**Changed in phase 03:** run `make search-setup` after migration and seed before the full test suite; search now needs its pinned local model and index.

From Git's root, with Docker running:

```sh
make setup  # Install the locked tools and create missing local settings.
make up  # Start Postgres and Redis.
make migrate && make seed  # Create tables and the template.
make migrate && make seed  # Repeat safely without duplicating records.
make check  # Run lint, formatting, strict types and fast tests.
make test-all  # Include real Postgres tests.
```

Historical Phase 1 output; current counts are in the Phase 3 guide:

```text
All checks passed!
39 files already formatted
Success: no issues found in 22 source files
============================== 41 passed in 0.37s ==============================
============================== 54 passed in 1.16s ==============================
```

Both seeds log `template.ready`, `customers: 50` and `seed_version: fernpay-v1`.
The isolation test creates two copies, changes one, and checks the source and
sibling remain unchanged. No test silently substitutes SQLite. From `relay/`,
`uv run --locked alembic check` should report `No new upgrade operations detected.`
The [verification record](../docs/verification/phase-01.md) includes clean-checkout evidence.

## What could go wrong

These failures occurred during development or deliberate validation:

| You see | It means | Fix |
|---|---|---|
| `Missing named argument "database_url" for "Settings"` | mypy did not understand settings populated from the environment. | Enable Pydantic's mypy plugin. |
| `I001 Import block is un-sorted or un-formatted` in migration hooks | Ruff classified the local migration directory differently from the installed Alembic library. | Explicitly classify `alembic` as third-party. |
| `approvals.no_approver_max_cent` and `Extra inputs are not permitted` | The threshold name is misspelled. | Restore `no_approver_max_cents`; do not ignore the error. |

The deliberate typo also reports the missing correct field. Duplicate YAML keys
fail before validation, rather than letting the last value silently win.

## New words

The [glossary](glossary.md) defines tables, rows, composite keys, constraints,
sessions, transactions, fixtures, advisory locks and YAML. A **savepoint** is an
inner rollback marker; tests use these so application commits never leave test
customers in your demo database.

## How this connects

Phase 0 supplied settings, logging and running services. Phase 1 gives them data
and a checked rulebook. **Changed in phase 02:** financial services, atomic audits, operation receipts
and concurrency tests now exist; see [the guide](phase-02-domain-services.md). There is still
no API, model, UI or enforced approval flow.

## Check yourself

1. Why does a foreign key include the sandbox as well as the local ID?
<details><summary>Answer</summary>The same local ID exists in many copies; both values identify the intended parent's independent row.</details>

2. Why freeze scenario time as well as the random seed?
<details><summary>Answer</summary>Repeatable amounts are insufficient if a charge's eligibility changes as real days pass.</details>

3. Does loading a valid policy file prove a refund is allowed?
<details><summary>Answer</summary>No. It proves the configuration is well formed; domain services and the future gate must check each actual action.</details>
