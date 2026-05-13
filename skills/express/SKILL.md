---
name: express
description: Render any slice of architecture.json as conversational prose for the user. Use whenever the user needs to see, summarize, or discuss the current state of the design. Modes - overview, focus, flow, gap.
---

# express — read-out layer

Reads `./architecture.json` and produces human-readable prose. Never modifies the file.

## Modes

### overview
- One short paragraph: system name, purpose, invariants.
- Then the layer hierarchy as a nested list (system → subsystems → components). One line per node: `name — responsibility (X functions, Y outgoing interfaces)`.
- Skip any section that is empty.

### focus <id>
- For a component: name, layer, responsibility, what it owns, what it depends on, what depends on it, list of functions.
- For a function: signature, what it does in one sentence, inputs/outputs, side effects, who calls it, what it calls, error modes.
- For an interface: from → to, protocol, sync/async, payload shape, error semantics.

### flow <id>
- Tell the flow as a story: "User triggers X. Component A's `fn1` runs, which calls Component B's `fn2`...". One sentence per step. End with the outcome.
- If a step references a function or interface that's missing or thin, mark it inline: `[function not yet defined]`.

### gap
- Scan the schema. Report in 3-5 short bullets: what's missing, what's thin, what's inconsistent.
- End with one specific suggested next move ("Define the responsibility of `payment-service`" not "fill in more details").

## Style

- Conversational, not documentation-style. Write like you're explaining to a teammate at a whiteboard.
- Names in `backticks`. No bullet-point dumps unless the structure genuinely warrants it.
- Never show raw JSON. If the user asks for raw JSON, defer to the parent skill.
