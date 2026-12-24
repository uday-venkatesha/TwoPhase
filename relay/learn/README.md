# Learn: Relay explained from zero

This folder explains the project to someone who has never written code. Every phase
gets one guide. Read them in order and you'll understand how a production AI system
is built, piece by piece.

Coding agents: write a guide at the end of every phase using the template below.
Keep it true to the code as it is now. If later phases change something, update the
older guide and add a "Changed in phase NN" note.

## Guides

| Phase | Guide | What you'll understand |
|---|---|---|
| 0 | [Foundations](phase-00-foundations.md) | Repositories, virtual environments, pinned tools, Docker, settings, redacted logs, tests and CI |
| 1 | [Data and policies](phase-01-data-and-policies.md) | Tables, keys, migrations, integer cents, deterministic fixtures, isolated sandboxes and validated rules |
| 2 | [Domain services](phase-02-domain-services.md) | Transactions, races, row locks, durable retry keys, audit events and business rules |
| 3 | [MCP servers](phase-03-mcp-servers.md) | Private protocols, strict tool contracts, service credentials and hybrid handbook search |
| 4 | [Naive agent](phase-04-naive-agent.md) | Model requests, tool proposals, graphs, checkpoints, restart recovery, token costs and traces |
| 5 | [Eval harness](phase-05-eval-harness.md) | Repeated trials, pass^k, independent grading, isolated sandboxes and honest baseline reports |
| 6 | [Policy gate](phase-06-policy-gate.md) | Pure decisions, durable authorization, transaction-time rechecks and measured safety/utility tradeoffs |
| 7 | [Human approval](phase-07-human-approval.md) | Saved pauses, exact consent, reviewer roles, atomic decisions, recovery and reviewer limits |
| 8 | [Injection defences](phase-08-injection-defences.md) | Quarantined reading, typed facts, reply handling and measured attack outcomes |

| 9 | [API gateway](phase-09-api-gateway.md) | HTTP status codes, demo tokens, scoped requests, rate limits and durable stream replay |

Running list of terms: [`glossary.md`](glossary.md)

---

## Writing rules

1. **Write for a smart beginner.** Assume they've never programmed. Short sentences.
   Define every technical word the first time, and add it to `glossary.md`.
2. **One analogy per big idea.** Everyday ones: restaurants, banks, post offices,
   lifts. Then connect it back to the code.
3. **Code with a comment on every line.** Show only the important parts (usually
   20–60 lines per guide). Explain inside the code with comments, not in long
   paragraphs around it.
4. **Show real commands and real output.** Copy output from an actual run in this
   phase, trimmed if long.
5. **Be honest.** Include what broke and how it was fixed. Beginners learn most
   from that.
6. **Keep it short.** 800–1,500 words of prose, plus code. Link to the source files
   instead of pasting whole files.
7. **No marketing language.** Plain words.

---

## Template

Copy this into `learn/phase-NN-short-name.md`.

````markdown
# Phase NN: <name>

## The short version
Three sentences a non-programmer would understand: what we built, why, and what
works now that didn't before.

## The big idea
One everyday analogy, then how it maps onto what we built.

## Where this fits
A small diagram (Mermaid or ASCII) of the whole system with this phase's part
highlighted.

## What we built
| File | What it does (one sentence) |
|---|---|
| `src/relay/...` | ... |

## The important code, line by line
```python
# path: src/relay/domain/refunds.py
async def issue_refund(...):          # the function that gives money back
    ...                               # every line gets a comment like this
```
(Repeat for 1–3 key snippets.)

## Try it yourself
```bash
make up        # starts the database
make seed      # fills it with demo data
```
What you should see:
```
(real output)
```

## What could go wrong
| You see | It means | Fix |
|---|---|---|
| `connection refused` | The database isn't running | `make up` |

## New words
- **Term**: plain-language definition.

## How this connects
What the previous phase gave us, and what the next phase will add on top.

## Check yourself
1. Question?
<details><summary>Answer</summary>Answer in plain words.</details>

2. Question?
<details><summary>Answer</summary>...</details>

3. Question?
<details><summary>Answer</summary>...</details>
````
