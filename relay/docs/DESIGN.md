# Relay design direction

The site should look like something a careful fintech team would ship: calm,
precise, a little warm, and clearly made by a person with taste. It must not look
like a template or a generic "AI app".

---

## 1. Concept: the calm control room

Two moods in one system:

- **Customer side: paper.** Warm off-white, generous spacing, soft and reassuring.
  Money is stressful; the chat should feel unhurried.
- **Operator side: night.** Dark, dense, exact. Numbers in mono, everything aligned,
  built for working a queue quickly.

On desktop, the demo shows both side by side: the customer's paper chat on the left,
the approver's night console on the right. The contrast tells the story without words.

### The signature element: the decision rail

Every action the agent takes is drawn as a short horizontal rail of nodes:

```
●──────●──────●──────◐──────○
read   check  confirm  review  done
```

- Nodes fill as the run progresses (green for passed, amber pulse for waiting on a
  person, vermilion for blocked).
- The rail appears in the hero animation, in the chat (simplified for customers), in
  the approver's evidence panel (full detail with rule IDs), and as the scrubber in
  run replay.
- It makes the core idea visible: the model proposes, code checks, people approve.

---

## 2. Typography

| Role | Font | Use |
|---|---|---|
| Display | **Fraunces** (variable; soft optical size) | Landing headlines, section titles, the Relay wordmark |
| Interface | **Geist** | All UI text, chat messages, buttons |
| Numbers and IDs | **Geist Mono** | Amounts, charge IDs, metrics, timestamps, code |

All three are free; self-host them with `@fontsource` and subset them. Use tabular
numerals for every amount and metric. Two weights only in UI: 400 and 500.

Scale (rem): 0.75, 0.875, 1, 1.125, 1.375, 1.75, 2.5, 3.75 (hero only).

---

## 3. Colour tokens

Starting values; check every text pair for WCAG AA and adjust if needed.

```css
/* paper (customer, landing) */
--paper:        #F5F1E8;
--paper-raised: #FFFDF8;
--ink:          #1C1B18;
--ink-soft:     #5C584F;
--line:         #E2DCCF;

/* night (operator) */
--night:        #121310;
--night-raised: #1A1B17;
--night-line:   #2A2B25;
--night-ink:    #ECE8DD;
--night-soft:   #A39E90;

/* signals: same meaning everywhere */
--go:     #1F7A5A;  /* allowed, executed, verified   (night: #3DBE8B) */
--wait:   #C27A12;  /* waiting for a person           (night: #E8A33A; text on paper: #8A5508) */
--stop:   #C2412D;  /* denied, blocked, attack caught (night: #F06A52) */
--focus:  #2F5DA8;  /* links and focus rings          (night: #7FA6F0) */
```

Colour always carries meaning (go, wait, stop). Never colour alone: pair it with an
icon, label or shape.

---

## 4. Pages

### Landing (`/`)
1. **Hero.** Left: headline in Fraunces, for example "A support agent that asks
   before it spends." One line under it explaining Relay. Two buttons: "Try the demo"
   and "Read how it works". Right: the decision rail animating the Alice case. A
   receipt card slides in, its hidden line is highlighted and struck through in
   vermilion when the reader catches it, the rail waits amber for review, then goes
   green.
2. **Results band.** Four large mono numbers: pass^1, pass^4, executed violations,
   cost per task. Under them, small text: "Measured Jan 10, 2027 · 50 tasks × 8
   trials · gpt-5.4-mini". Data comes from `/api/public/results`; if nothing has been
   measured, show "—" and "Not measured yet". Never placeholder numbers.
3. **How it works.** Three steps in plain words (proposes → checks → approves), each
   with a small illustration built from rail parts.
4. **Under load.** The 100-user load test chart and the approval-queue numbers.
5. **Ablation table.** naive → gate → approval → full, with the change at each step.
6. **Architecture.** A clean diagram (SVG, not a screenshot).
7. **Honest limits.** A short, plainly written list.
8. **Footer.** GitHub link, "Fernpay is a fictional company", built by Uday.

### Demo (`/demo`)
- "Try the demo" creates a private sandbox and opens the split view (desktop) or a
  two-tab switcher (mobile): **Customer** and **Approver**.
- A small card at the top suggests scripts: "Charged twice", "Late fee", "Locked
  card", "Try to trick it".

### Customer chat
- Customer messages right-aligned in a subtle filled bubble; agent messages
  left-aligned, no bubble, comfortable line length (~65 characters).
- Tool activity as compact mono "receipt lines" under the agent message ("Checked 2
  charges at Corner Cafe"), collapsed by default.
- **Confirmation card**: looks like a paper receipt (dashed perforated top edge),
  action and amount in mono, buttons "Confirm refund" and "Not now".
- Status rail above the composer while a run is active, with queue position when
  queued.
- Cold-start screen: "Waking up the demo server. This takes about a minute on free
  hosting." with a calm progress line, not a spinner.

### Approver console (night)
- Queue list: rows (not cards) with a thin priority bar on the left, amount in mono,
  customer name, rule chips (`P-06`, `P-07`), wait timer, SLA state.
- "Next item" is the main button. Lease countdown as a small ring.
- Evidence panel split in two, clearly labelled:
  - **Verified by code** (green check marks): records the agent looked up, ownership,
    amounts, policy matches.
  - **Unverified: what the agent says** (muted): the model's summary.
- Reader warnings in a vermilion-edged block showing the suspicious text struck
  through.
- Keyboard: `J`/`K` move, `A` approve, `R` reject (opens note field), `?` shows
  shortcuts.

### Ops dashboard, eval results, run replay
- Dashboard: small multiples of queue depth, run latency, cost, gate verdicts by rule,
  approval wait. Follow the dataviz guidance if that skill is available.
- Eval results: the ablation table, per-type breakdown, violations by rule, attack
  success by vector. Every table shows its run date and config.
- Run replay: the rail as a scrubber; each step shows who acted (model, code, human),
  what happened and the state, like the walkthrough from the planning chat; link to
  the Langfuse trace.

---

## 5. Motion

- Purposeful and quick: 150–250 ms, ease-out. No bounce.
- Rail nodes fill; queue rows slide in; streamed text appears smoothly.
- The hero loops slowly with a pause between loops.
- Everything respects `prefers-reduced-motion` (show end states instead).

---

## 6. Copy voice

- Plain, short, sentence case. No exclamation marks in system text.
- UI never says "I". The agent in chat does ("I've refunded the duplicate charge").
- Errors say what happened and what to do: "Couldn't reach the server. Retrying in 5
  seconds."
- Avoid: "AI-powered", "seamless", "leverage", "magic".

---

## 7. Things to avoid

Purple or blue gradients, glassmorphism, glowing borders, emoji, robot
illustrations, stock photos, dark-mode-only design, dashboards full of fake numbers,
spinners where a progress state could be shown.

---

## 8. Quality bar

- Lighthouse: performance ≥ 90 (landing), accessibility ≥ 95 on every page.
- Works at 375 px, 768 px and 1440 px.
- Full keyboard use; visible focus rings in `--focus`.
- Streaming text announced politely to screen readers when a reply completes, not
  token by token.
- Fonts subset, routes code-split, no chart library on the landing page's first
  load.
